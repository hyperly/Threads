from __future__ import annotations

import logging
import threading
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.coordination import coordination
from app.core.database import SessionLocal
from app.core.tenancy import tenant_context
from app.models.account import Account
from app.models.memory_engage import DailyFollowerSnapshot
from app.models.publish import PublishTask
from app.schemas.memory_engage import DailyFollowerRecordRequest
from app.services.analytics import collect_due_insights, record_daily_followers
from app.services.job_queue import enqueue_job
from app.services.threads_publisher import (
    execute_publish_task,
    refresh_token_if_needed,
    sanitize_error_message,
)

logger = logging.getLogger("threads.scheduler")


def enqueue_due_publish_tasks(
    db: Session,
    *,
    now: datetime | None = None,
    dry_run: bool | None = None,
) -> dict[str, int]:
    """Leader-only enqueue mode: push due SCHEDULED/RETRY_WAIT PublishTasks into persistent `jobs` queue."""
    from app.services.platform_ops import is_global_publish_kill_switch_enabled

    ks_enabled, _ks_reason = is_global_publish_kill_switch_enabled(db)
    if ks_enabled:
        return {"due": 0, "enqueued": 0, "deduped": 0, "halted_by_kill_switch": 1}

    now = now or datetime.now(timezone.utc)
    due_tasks = list(
        db.scalars(
            select(PublishTask)
            .where(
                PublishTask.status.in_(("SCHEDULED", "RETRY_WAIT")),
                PublishTask.is_deleted.is_(False),
                PublishTask.scheduled_at <= now,
            )
            .order_by(PublishTask.scheduled_at.asc())
            .execution_options(skip_tenant_filter=True)
        ).all()
    )
    enqueued = 0
    deduped = 0
    for task in due_tasks:
        _job, created = enqueue_job(
            db,
            job_type="publish",
            payload={"publish_task_id": task.id, "dry_run": dry_run},
            idempotency_key=f"sched-pub:{task.id}:{task.retry_count}",
            run_after=now,
            tenant_id=task.tenant_id,
            workspace_id=task.workspace_id,
        )
        if created:
            enqueued += 1
        else:
            deduped += 1
    return {"due": len(due_tasks), "enqueued": enqueued, "deduped": deduped}


def run_due_publish_tasks(
    db: Session,
    *,
    now: datetime | None = None,
    dry_run: bool | None = None,
) -> dict[str, int]:
    """SCHED-1 / SCHED-4: Execute all SCHEDULED/RETRY_WAIT PublishTasks whose scheduled_at <= now."""

    now = now or datetime.now(timezone.utc)
    due_tasks = list(
        db.scalars(
            select(PublishTask)
            .where(
                PublishTask.status.in_(("SCHEDULED", "RETRY_WAIT")),
                PublishTask.is_deleted.is_(False),
                PublishTask.scheduled_at <= now,
            )
            .order_by(PublishTask.scheduled_at.asc())
            .execution_options(skip_tenant_filter=True)
        ).all()
    )

    published = 0
    expired = 0
    failed = 0
    for task in due_tasks:
        try:
            with tenant_context(db, tenant_id=task.tenant_id, workspace_id=task.workspace_id):
                updated = execute_publish_task(db, task.id, dry_run=dry_run, now=now)
            if updated.status == "PUBLISHED":
                published += 1
            elif updated.status == "EXPIRED":
                expired += 1
            else:
                failed += 1
        except Exception as exc:
            failed += 1
            logger.warning("Scheduled publish task %s failed: %s", task.id, sanitize_error_message(str(exc)))

    return {"due": len(due_tasks), "published": published, "expired": expired, "failed": failed}


def run_auto_token_refresh(
    db: Session,
    *,
    now: datetime | None = None,
    dry_run: bool | None = None,
) -> dict[str, int]:
    """API-3: Auto-refresh long-lived OAuth tokens expiring within 7 days."""

    now = now or datetime.now(timezone.utc)
    use_dry_run = settings.threads_publish_dry_run if dry_run is None else dry_run
    accounts = list(
        db.scalars(
            select(Account).where(
                Account.status == "ACTIVE",
                Account.oauth_access_token != "",
            )
        ).all()
    )

    refreshed = 0
    failed = 0
    for acc in accounts:
        try:
            did_refresh = refresh_token_if_needed(db, acc, now=now, dry_run=use_dry_run)
            if did_refresh:
                db.commit()
                refreshed += 1
        except Exception as exc:
            db.rollback()
            failed += 1
            logger.warning("Auto token refresh for %s failed: %s", acc.handle, sanitize_error_message(str(exc)))

    return {"checked": len(accounts), "refreshed": refreshed, "failed": failed}


def run_daily_follower_snapshots(
    db: Session,
    *,
    snapshot_date: date | None = None,
    dry_run: bool | None = None,
) -> dict[str, int]:
    """DATA-1: Ensure every ACTIVE account has a daily follower snapshot (never gaps)."""

    target_date = snapshot_date or date.today()
    accounts = list(
        db.scalars(select(Account).where(Account.status == "ACTIVE")).all()
    )
    existing_account_ids = set(
        db.scalars(
            select(DailyFollowerSnapshot.account_id).where(
                DailyFollowerSnapshot.snapshot_date == target_date
            )
        ).all()
    )

    recorded = 0
    failed = 0
    for acc in accounts:
        if acc.id in existing_account_ids:
            continue
        try:
            record_daily_followers(
                db,
                DailyFollowerRecordRequest(
                    account_id=acc.id,
                    snapshot_date=target_date,
                    dry_run=dry_run,
                ),
            )
            recorded += 1
        except Exception as exc:
            db.rollback()
            failed += 1
            logger.warning("Daily follower snapshot for %s failed: %s", acc.handle, sanitize_error_message(str(exc)))

    return {"checked": len(accounts), "recorded": recorded, "failed": failed}


def run_due_insights_collection(
    db: Session,
    *,
    now: datetime | None = None,
    dry_run: bool | None = None,
) -> dict[str, int]:
    """DATA-2: Collect due D1 / D3 / D7 post insights snapshots."""

    now = now or datetime.now(timezone.utc)
    try:
        res = collect_due_insights(db, dry_run=dry_run, now=now)
        return {"collected": res.collected_count, "failed": 0}
    except Exception as exc:
        logger.warning("Due insights collection failed: %s", sanitize_error_message(str(exc)))
        return {"collected": 0, "failed": 1}


def run_daily_autopilot_job(
    db: Session,
    *,
    now: datetime | None = None,
) -> dict[str, int]:
    """Run independent daily-life autopilot generation & approval-deadline finalization."""

    now = now or datetime.now(timezone.utc)
    try:
        from app.services.daily_autopilot import run_autopilot_tick

        return run_autopilot_tick(db, now=now)
    except Exception as exc:
        logger.warning("Daily autopilot tick failed: %s", sanitize_error_message(str(exc)))
        return {"checked": 0, "generated": 0, "auto_approved": 0, "skipped_timeout": 0, "failed": 1}


def run_case_sheet_sync_job(
    db: Session,
    *,
    now: datetime | None = None,
) -> dict[str, int]:
    """Run periodic one-way Google Sheet case library sync for enabled workspaces."""

    now = now or datetime.now(timezone.utc)
    try:
        from app.services.google_sheet_sync import run_due_case_sheet_sync

        return run_due_case_sheet_sync(db, now=now)
    except Exception as exc:
        logger.warning("Case sheet sync tick failed: %s", sanitize_error_message(str(exc)))
        return {"checked": 0, "synced": 0, "failed": 1}


def run_scheduler_tick(
    db: Session,
    *,
    now: datetime | None = None,
    dry_run: bool | None = None,
    enqueue_only: bool = False,
) -> dict[str, Any]:
    """Run one leader-elected, idempotent scheduler cycle across all periodic jobs."""

    now = now or datetime.now(timezone.utc)
    with coordination.try_scheduler_leader_lock(db) as is_leader:
        if not is_leader:
            return {"ran_at": now.isoformat(), "skipped_non_leader": True}
        return {
            "ran_at": now.isoformat(),
            "leader": True,
            "token_refresh": run_auto_token_refresh(db, now=now, dry_run=dry_run),
            "autopilot": run_daily_autopilot_job(db, now=now),
            "case_sheet_sync": run_case_sheet_sync_job(db, now=now),
            "publish": (
                enqueue_due_publish_tasks(db, now=now, dry_run=dry_run)
                if enqueue_only
                else run_due_publish_tasks(db, now=now, dry_run=dry_run)
            ),
            "daily_followers": run_daily_follower_snapshots(db, snapshot_date=now.date(), dry_run=dry_run),
            "insights": run_due_insights_collection(db, now=now, dry_run=dry_run),
        }


class BackgroundScheduler:
    """Lightweight daemon-thread scheduler wired into FastAPI lifespan."""

    def __init__(self) -> None:
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._running = False
        self._tick_count = 0
        self._last_tick: dict[str, Any] | None = None
        self._last_error: str | None = None

    def start(self, interval_seconds: int | None = None) -> None:
        with self._lock:
            if self._running:
                return
            self._stop_event.clear()
            interval = max(5, int(interval_seconds or settings.scheduler_interval_seconds))
            self._running = True
            self._thread = threading.Thread(
                target=self._loop,
                args=(interval,),
                name="threads-core-scheduler",
                daemon=True,
            )
            self._thread.start()
            logger.info("BackgroundScheduler started (interval=%ss)", interval)

    def stop(self) -> None:
        with self._lock:
            if not self._running:
                return
            self._stop_event.set()
            self._running = False
            thread = self._thread
            self._thread = None
        if thread is not None and thread.is_alive():
            thread.join(timeout=3.0)
        logger.info("BackgroundScheduler stopped")

    def _loop(self, interval_seconds: int) -> None:
        while not self._stop_event.is_set():
            db = SessionLocal()
            try:
                summary = run_scheduler_tick(db)
                with self._lock:
                    self._tick_count += 1
                    self._last_tick = summary
                    self._last_error = None
            except Exception as exc:
                with self._lock:
                    self._last_error = sanitize_error_message(str(exc))
                logger.exception("Scheduler tick error: %s", self._last_error)
            finally:
                db.close()
            self._stop_event.wait(timeout=interval_seconds)

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "enabled": settings.enable_background_scheduler,
                "running": self._running,
                "interval_seconds": settings.scheduler_interval_seconds,
                "tick_count": self._tick_count,
                "last_tick": self._last_tick,
                "last_error": self._last_error,
            }


scheduler = BackgroundScheduler()
