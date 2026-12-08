"""Phase 3 Async Engine, State Machine, Distributed Coordination, and Signed Object Storage Tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs

import httpx
from sqlalchemy import select

from app.core.config import settings
from app.core.coordination import coordination
from app.models.account import Account, Persona
from app.models.candidate import Candidate
from app.models.jobs import AsyncJob, OutboxEvent, PersistedGenerationPlan
from app.models.publish import PublishTask
from app.services.asset_renderer import AssetRenderer
from app.services.job_queue import enqueue_job, run_worker_once
from app.services.object_storage import (
    AssetStorage,
    build_s3_presigned_get_url,
    mint_signed_asset_token,
    verify_signed_asset_token,
)
from app.services.scheduler import enqueue_due_publish_tasks, run_scheduler_tick
from app.services.seed_loader import load_brand_from_json, load_persona_from_json, load_seed_cases
from app.services.threads_publisher import (
    claim_publish_task,
    execute_publish_task,
    reset_circuit_breakers,
)


def _seed(db):
    reset_circuit_breakers()
    load_brand_from_json(db)
    load_persona_from_json(db)
    load_seed_cases(db)


def test_async_generation_job_202_idempotency_persisted_plan_worker_and_sse(client, db_session):
    """§2.7: POST /generation-jobs returns 202 + job_id, deduplicates via Idempotency-Key, persists plan, worker executes, SSE streams."""
    _seed(db_session)
    persona = db_session.scalar(select(Persona))
    assert persona is not None

    req_body = {
        "mode": "single",
        "plan_request": {
            "brand_id": settings.default_brand_id,
            "persona_key": persona.persona_key,
            "genre": "short-story",
            "topic": "coffee date humor",
            "want_pr": False,
        },
        "render_asset": False,
        "persist": True,
        "dispatch_background": False,
    }

    r1 = client.post("/api/v1/generation-jobs", json=req_body, headers={"Idempotency-Key": "gen-idem-001"})
    assert r1.status_code == 202, r1.text
    job1 = r1.json()
    assert job1["status"] == "QUEUED"
    assert job1["quota_reserved"] == 1

    # Duplicate Idempotency-Key returns the EXACT same job without double-creating or double-charging
    r2 = client.post("/api/v1/generation-jobs", json=req_body, headers={"Idempotency-Key": "gen-idem-001"})
    assert r2.status_code == 202
    assert r2.json()["id"] == job1["id"]

    # Server-side PersistedGenerationPlan exists
    assert db_session.scalar(select(PersistedGenerationPlan)) is not None

    # Dedicated worker claims and processes the job
    processed = run_worker_once(db_session, worker_id="gen-worker-1", job_types=("generation",))
    assert processed is not None
    assert processed.id == job1["id"]
    assert processed.status == "SUCCEEDED"
    assert processed.stage == "done"
    assert processed.progress == 100
    assert processed.result is not None
    assert processed.result["candidate"]["id"]

    # Outbox event written atomically
    ev = db_session.scalar(select(OutboxEvent).where(OutboxEvent.event_type == "generation.completed"))
    assert ev is not None and ev.aggregate_id == job1["id"]

    # GET status & SSE stream return terminal state cleanly
    r_get = client.get(f"/api/v1/generation-jobs/{job1['id']}")
    assert r_get.status_code == 200
    assert r_get.json()["status"] == "SUCCEEDED"

    r_sse = client.get(f"/api/v1/generation-jobs/{job1['id']}/events")
    assert r_sse.status_code == 200
    assert "text/event-stream" in r_sse.headers.get("content-type", "")
    assert "event: stage" in r_sse.text
    assert '"stage": "done"' in r_sse.text


def test_atomic_publish_claim_prevents_duplicates_and_defers_retries_without_sleep(db_session):
    """§2.7: Atomic SCHEDULED -> CLAIMED prevents concurrent double-publish; defer_retries schedules RETRY_WAIT job with zero sleep."""
    _seed(db_session)
    acct = db_session.scalar(select(Account))
    persona = db_session.scalar(select(Persona))
    assert acct is not None and persona is not None
    acct.oauth_access_token = "live_token_phase3_123456"
    acct.oauth_token_expires_at = datetime.now(timezone.utc) + timedelta(days=30)

    cand = Candidate(
        account_id=acct.id,
        persona_id=persona.id,
        genre="short-story",
        post_type="日常贴",
        body="atomic state machine verification post.",
        review_status="APPROVED",
    )
    db_session.add(cand)
    db_session.flush()
    task = PublishTask(
        candidate_id=cand.id,
        account_id=acct.id,
        scheduled_at=datetime.now(timezone.utc),
        status="SCHEDULED",
        max_retries=3,
    )
    db_session.add(task)
    db_session.commit()

    # 1. Two workers race to claim the same PublishTask -> strictly ONE wins!
    win1 = claim_publish_task(db_session, task.id, worker_id="worker-A")
    win2 = claim_publish_task(db_session, task.id, worker_id="worker-B")
    assert win1 is True
    assert win2 is False

    # Reset to SCHEDULED to test defer_retries=True on HTTP 503
    task.status = "SCHEDULED"
    task.locked_by = None
    db_session.commit()

    def _handler_503(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": {"message": "Meta temporary outage"}}, request=request)

    http_503 = httpx.Client(transport=httpx.MockTransport(_handler_503))
    now = datetime.now(timezone.utc)
    res = execute_publish_task(
        db_session,
        task.id,
        dry_run=False,
        http_client=http_503,
        now=now,
        worker_id="worker-pub-1",
        defer_retries=True,
    )
    assert res.status == "RETRY_WAIT"
    assert res.retry_count == 1
    assert res.locked_by is None

    # Delayed retry AsyncJob was atomically enqueued with run_after > now (no time.sleep!)
    retry_job = db_session.scalar(select(AsyncJob).where(AsyncJob.job_type == "publish", AsyncJob.status == "RETRY_WAIT"))
    assert retry_job is not None
    run_after = retry_job.run_after
    if run_after.tzinfo is None:
        run_after = run_after.replace(tzinfo=timezone.utc)
    assert run_after > now


def test_chat_screenshot_publishes_as_real_threads_image_via_signed_public_url(client, db_session, tmp_path, monkeypatch):
    """§2.10: Chat-log PNG renders to tenant-prefixed storage, serves via signed public URL, and publishes as Threads IMAGE."""
    _seed(db_session)
    monkeypatch.setattr(settings, "rendered_assets_dir", str(tmp_path))
    monkeypatch.setattr(settings, "public_api_base_url", "https://api.saas-threads.example")

    renderer = AssetRenderer(output_dir=tmp_path, use_playwright=False, tenant_id="org_img")
    signed_url = renderer.render(
        "chat-log",
        {
            "messages": [
                {"side": "left", "text": "did you seriously bring two iced coffees"},
                {"side": "right", "text": "one for now and one for when we walk back"},
            ]
        },
        tenant_id="org_img",
    )
    assert signed_url.startswith("/api/v1/assets/signed/")

    # Signed endpoint serves real PNG unauthenticated (so Meta crawler can fetch it), rejects tampered tokens
    r_png = client.get(signed_url)
    assert r_png.status_code == 200
    assert r_png.headers["content-type"] == "image/png"
    assert r_png.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert client.get("/api/v1/assets/signed/tampered.deadbeef").status_code == 403

    # Expired token rejected
    expired_tok = mint_signed_asset_token("tenants/org_img/assets/test.png", ttl_seconds=60, now_ts=1000)
    assert verify_signed_asset_token(expired_tok, now_ts=2000) is None

    # Publish candidate with rendered chat PNG -> Threads API MUST receive media_type=IMAGE + HTTPS image_url!
    acct = db_session.scalar(select(Account))
    persona = db_session.scalar(select(Persona))
    assert acct is not None and persona is not None
    acct.oauth_access_token = "live_token_img_publish"
    acct.oauth_token_expires_at = datetime.now(timezone.utc) + timedelta(days=30)

    cand = Candidate(
        account_id=acct.id,
        persona_id=persona.id,
        genre="chat-log",
        post_type="日常贴",
        body="still thinking about this screenshot.",
        rendered_asset_url=signed_url,
        review_status="APPROVED",
    )
    db_session.add(cand)
    db_session.flush()
    task = PublishTask(
        candidate_id=cand.id,
        account_id=acct.id,
        scheduled_at=datetime.now(timezone.utc),
        status="SCHEDULED",
    )
    db_session.add(task)
    db_session.commit()

    captured_create: dict[str, str] = {}

    def _handler_img(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path.endswith("/me/threads"):
            parsed = {k: v[0] for k, v in parse_qs(request.content.decode("utf-8")).items()}
            captured_create.update(parsed)
            return httpx.Response(200, json={"id": "img_container_55"}, request=request)
        if request.method == "GET" and request.url.path.endswith("/img_container_55"):
            return httpx.Response(200, json={"status": "FINISHED"}, request=request)
        if request.method == "POST" and request.url.path.endswith("/me/threads_publish"):
            return httpx.Response(200, json={"id": "live_img_post_77"}, request=request)
        return httpx.Response(404, json={}, request=request)

    pub_task = execute_publish_task(
        db_session,
        task.id,
        dry_run=False,
        http_client=httpx.Client(transport=httpx.MockTransport(_handler_img)),
    )
    assert pub_task.status == "PUBLISHED"
    assert pub_task.threads_post_id == "live_img_post_77"
    assert captured_create["media_type"] == "IMAGE"
    assert captured_create["image_url"].startswith("https://api.saas-threads.example/api/v1/assets/signed/")

    # S3 / Cloudflare R2 SigV4 presigned URL generation check
    monkeypatch.setattr(settings, "s3_endpoint_url", "https://acct.r2.cloudflarestorage.com")
    monkeypatch.setattr(settings, "s3_bucket_name", "threads-assets")
    monkeypatch.setattr(settings, "s3_region", "auto")
    monkeypatch.setattr(settings, "s3_access_key_id", "AKIAEXAMPLE")
    monkeypatch.setattr(settings, "s3_secret_access_key", "SECRETEXAMPLE")
    s3_url = build_s3_presigned_get_url("tenants/org_img/assets/demo.png", ttl_seconds=600)
    assert "X-Amz-Algorithm=AWS4-HMAC-SHA256" in s3_url
    assert "X-Amz-Signature=" in s3_url
    assert "/threads-assets/tenants/org_img/assets/demo.png" in s3_url


def test_redis_coordination_breaker_rate_limit_and_scheduler_leader_lock(db_session, monkeypatch):
    """§2.7: Redis-shared circuit breaker, 24h publish limiter, and single-leader scheduler election."""

    class _FakePipe:
        def __init__(self, store: dict):
            self._store = store
            self._ops: list = []

        def zremrangebyscore(self, key, _min_s, max_s):
            self._ops.append(("zrem", key, max_s))

        def zadd(self, key, mapping):
            self._ops.append(("zadd", key, mapping))

        def expire(self, _key, _ttl):
            pass

        def execute(self):
            for op in self._ops:
                if op[0] == "zrem":
                    z = self._store.setdefault(op[1], {})
                    self._store[op[1]] = {k: v for k, v in z.items() if v > op[2]}
                elif op[0] == "zadd":
                    z = self._store.setdefault(op[1], {})
                    z.update(op[2])

    class _FakeRedis:
        def __init__(self):
            self.kv: dict[str, str] = {}
            self.zsets: dict[str, dict[str, float]] = {}

        def set(self, key, val, nx=False, ex=None):
            if nx and key in self.kv:
                return False
            self.kv[key] = str(val)
            return True

        def get(self, key):
            return self.kv.get(key)

        def delete(self, key):
            self.kv.pop(key, None)

        def scan_iter(self, match="*"):
            prefix = match.rstrip("*")
            return [k for k in list(self.kv.keys()) if k.startswith(prefix)]

        def pipeline(self):
            return _FakePipe(self.zsets)

        def zremrangebyscore(self, key, _min_s, max_s):
            z = self.zsets.setdefault(key, {})
            self.zsets[key] = {k: v for k, v in z.items() if v > max_s}

        def zcard(self, key):
            return len(self.zsets.get(key, {}))

    fake_redis = _FakeRedis()
    monkeypatch.setattr(settings, "redis_enabled", True)
    coordination.set_redis_client(fake_redis)
    try:
        now = datetime.now(timezone.utc)
        coordination.open_circuit_breaker("acc_redis_1", open_until=now + timedelta(hours=2), now=now)
        assert "cb:acc_redis_1" in fake_redis.kv
        assert coordination.get_circuit_open_until("acc_redis_1", now=now) is not None

        coordination.record_account_publish("acc_redis_1", now=now)
        assert coordination.get_account_publishes_last_24h(db_session, "acc_redis_1", now=now) == 1

        # Leader lock held by another node -> scheduler tick cleanly skips as non-leader!
        fake_redis.set("lock:scheduler:leader", "other-replica-99", nx=True, ex=45)
        tick_skipped = run_scheduler_tick(db_session, now=now, enqueue_only=True)
        assert tick_skipped.get("skipped_non_leader") is True

        # Release other node's lock -> this node becomes leader and runs tick
        fake_redis.delete("lock:scheduler:leader")
        tick_ok = run_scheduler_tick(db_session, now=now, enqueue_only=True)
        assert tick_ok.get("leader") is True
    finally:
        coordination.set_redis_client(None)
        coordination._redis_init_attempted = False


def test_failed_async_job_refunds_reserved_quota_and_writes_outbox(db_session):
    """§2.7: Terminal job failure refunds pre-reserved quota (quota_reserved=0) and records job.failed OutboxEvent."""
    job, created = enqueue_job(
        db_session,
        job_type="generation",
        payload={"plan_id": "nonexistent_plan_id"},
        quota_reserved=2,
        max_attempts=1,
    )
    assert created is True
    assert job.quota_reserved == 2

    done = run_worker_once(db_session, worker_id="gen-fail-worker", job_types=("generation",))
    assert done is not None
    assert done.status == "FAILED"
    assert done.quota_reserved == 0  # Refunded!

    outbox = db_session.scalar(select(OutboxEvent).where(OutboxEvent.event_type == "job.failed"))
    assert outbox is not None and outbox.aggregate_id == job.id
