"""Distributed coordination primitives: Redis-backed circuit breaker, 24h account rate limiter, and leader lock.

Gracefully falls back to PostgreSQL advisory locks / DB / in-process locks when Redis is disabled
so local dev and tests require zero external infrastructure while production clusters share state seamlessly.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Iterator

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.publish import PublishTask

logger = logging.getLogger("threads.coordination")

_SCHEDULER_PG_ADVISORY_LOCK_ID = 88421001


class CoordinationBackend:
    """Shared circuit-breaker, per-account 24h publish rate-limiter, and scheduler leader lock."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._mem_breakers: dict[str, datetime] = {}
        self._mem_leader_lock = threading.Lock()
        self._redis_client: Any = None
        self._redis_init_attempted = False
        self._node_id = f"node-{uuid.uuid4().hex[:8]}"

    def _get_redis(self) -> Any:
        if not settings.redis_enabled:
            return None
        if self._redis_client is not None:
            return self._redis_client
        if self._redis_init_attempted:
            return None
        self._redis_init_attempted = True
        try:
            import redis  # type: ignore[import-not-found]

            client = redis.Redis.from_url(settings.redis_url, decode_responses=True, socket_timeout=2.0)
            client.ping()
            self._redis_client = client
            logger.info("Connected to Redis coordination backend at %s", settings.redis_url)
            return self._redis_client
        except Exception as exc:
            logger.warning("Redis unavailable (%s); falling back to local/DB coordination", exc)
            return None

    def set_redis_client(self, client: Any) -> None:
        """Inject a Redis (or mock Redis) client for production customization or unit testing."""
        self._redis_client = client
        self._redis_init_attempted = True

    def reset_circuit_breakers(self) -> None:
        with self._lock:
            self._mem_breakers.clear()
        r = self._get_redis()
        if r is not None:
            try:
                for key in r.scan_iter(match="cb:*"):
                    r.delete(key)
            except Exception:
                pass

    def open_circuit_breaker(self, account_id: str, *, open_until: datetime, now: datetime | None = None) -> None:
        ref_now = now or datetime.now(timezone.utc)
        ttl_sec = max(1, int((open_until - ref_now).total_seconds()))
        with self._lock:
            self._mem_breakers[account_id] = open_until
        r = self._get_redis()
        if r is not None:
            try:
                r.set(f"cb:{account_id}", open_until.isoformat(), ex=ttl_sec)
            except Exception as exc:
                logger.warning("Redis open_circuit_breaker failed: %s", exc)

    def get_circuit_open_until(self, account_id: str, *, now: datetime | None = None) -> datetime | None:
        ref_now = now or datetime.now(timezone.utc)
        r = self._get_redis()
        if r is not None:
            try:
                raw = r.get(f"cb:{account_id}")
                if raw:
                    dt = datetime.fromisoformat(str(raw))
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    if ref_now < dt:
                        return dt
                    return None
            except Exception as exc:
                logger.warning("Redis get_circuit_open_until failed: %s", exc)

        with self._lock:
            open_until = self._mem_breakers.get(account_id)
        if open_until is None or ref_now >= open_until:
            return None
        return open_until

    def record_account_publish(self, account_id: str, *, now: datetime | None = None) -> None:
        """Record a successful publish timestamp in Redis 24h sliding window (if Redis enabled)."""
        ref_now = now or datetime.now(timezone.utc)
        r = self._get_redis()
        if r is None:
            return
        try:
            key = f"rl:pub24h:{account_id}"
            ts = ref_now.timestamp()
            cutoff = ts - 86400.0
            pipe = r.pipeline()
            pipe.zremrangebyscore(key, "-inf", cutoff)
            pipe.zadd(key, {f"{ts}:{uuid.uuid4().hex[:6]}": ts})
            pipe.expire(key, 90000)
            pipe.execute()
        except Exception as exc:
            logger.warning("Redis record_account_publish failed: %s", exc)

    def get_account_publishes_last_24h(self, db: Session, account_id: str, *, now: datetime | None = None) -> int:
        """Return 24h publish count for an account (Redis sliding window when active, else DB count)."""
        ref_now = now or datetime.now(timezone.utc)
        r = self._get_redis()
        if r is not None:
            try:
                key = f"rl:pub24h:{account_id}"
                cutoff = ref_now.timestamp() - 86400.0
                r.zremrangebyscore(key, "-inf", cutoff)
                cnt = int(r.zcard(key))
                if cnt > 0:
                    return cnt
            except Exception as exc:
                logger.warning("Redis get_account_publishes_last_24h failed: %s", exc)

        cutoff_dt = ref_now - timedelta(hours=24)
        return int(
            db.scalar(
                select(func.count(PublishTask.id)).where(
                    PublishTask.account_id == account_id,
                    PublishTask.status.in_(["PUBLISHED", "DELETED"]),
                    PublishTask.published_at >= cutoff_dt,
                )
            )
            or 0
        )

    @contextmanager
    def try_scheduler_leader_lock(self, db: Session, *, ttl_seconds: int = 45) -> Iterator[bool]:
        """Acquire single-leader lock across scheduler replicas (Redis NX -> PG advisory lock -> local lock)."""
        r = self._get_redis()
        if r is not None:
            acquired = False
            try:
                acquired = bool(r.set("lock:scheduler:leader", self._node_id, nx=True, ex=ttl_seconds))
            except Exception:
                acquired = False
            try:
                yield acquired
            finally:
                if acquired:
                    try:
                        if r.get("lock:scheduler:leader") == self._node_id:
                            r.delete("lock:scheduler:leader")
                    except Exception:
                        pass
            return

        if db.bind is not None and db.bind.dialect.name == "postgresql":
            acquired = bool(
                db.execute(
                    text("SELECT pg_try_advisory_lock(:lid)"),
                    {"lid": _SCHEDULER_PG_ADVISORY_LOCK_ID},
                ).scalar()
            )
            try:
                yield acquired
            finally:
                if acquired:
                    try:
                        db.execute(
                            text("SELECT pg_advisory_unlock(:lid)"),
                            {"lid": _SCHEDULER_PG_ADVISORY_LOCK_ID},
                        )
                    except Exception:
                        pass
            return

        acquired = self._mem_leader_lock.acquire(blocking=False)
        try:
            yield acquired
        finally:
            if acquired:
                self._mem_leader_lock.release()


coordination = CoordinationBackend()
