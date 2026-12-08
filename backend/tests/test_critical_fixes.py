from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import select

from app.models.account import Account, Persona
from app.models.candidate import Candidate
from app.models.memory_engage import DailyFollowerSnapshot
from app.models.publish import ElementFeedback, PublishTask
from app.services.scheduler import run_scheduler_tick
from app.services.seed_loader import load_brand_from_json, load_persona_from_json, load_seed_cases
from app.services.threads_publisher import (
    execute_publish_task,
    reset_circuit_breakers,
    sanitize_error_message,
)


def _seed(db):
    reset_circuit_breakers()
    load_brand_from_json(db)
    load_persona_from_json(db)
    load_seed_cases(db)


def test_critical_1_background_scheduler_tick_executes_all_4_jobs(client, db_session):
    """Critical #1: Background scheduler runs due publish, 7-day token refresh, daily followers, and due D1 insights."""
    _seed(db_session)
    acct = db_session.scalar(select(Account))
    persona = db_session.scalar(select(Persona))
    assert acct is not None and persona is not None

    now = datetime.now(timezone.utc)

    # Set token expiring in 5 days (< 7 days threshold per API-3)
    acct.oauth_token_expires_at = now + timedelta(days=5)
    old_token = acct.oauth_access_token

    # Create a due SCHEDULED publish task (scheduled 5 minutes ago)
    cand = Candidate(
        account_id=acct.id,
        persona_id=persona.id,
        genre="short-story",
        post_type="日常贴",
        body="scheduler auto-published post for verification.",
        review_status="APPROVED",
    )
    db_session.add(cand)
    db_session.flush()

    due_task = PublishTask(
        candidate_id=cand.id,
        account_id=acct.id,
        scheduled_at=now - timedelta(minutes=5),
        status="SCHEDULED",
    )
    db_session.add(due_task)

    # Create an already-published task from 2 days ago (due for D1 insights)
    past_task = PublishTask(
        candidate_id=cand.id,
        account_id=acct.id,
        scheduled_at=now - timedelta(days=2),
        published_at=now - timedelta(days=2),
        threads_post_id="past_post_due_d1",
        status="PUBLISHED",
    )
    db_session.add(past_task)
    db_session.commit()

    summary = run_scheduler_tick(db_session, now=now, dry_run=True)

    assert summary["publish"]["published"] == 1
    assert summary["token_refresh"]["refreshed"] == 1
    assert summary["daily_followers"]["recorded"] == 1
    assert summary["insights"]["collected"] >= 1

    db_session.refresh(due_task)
    db_session.refresh(acct)
    assert due_task.status == "PUBLISHED"
    assert due_task.threads_post_id is not None
    assert acct.oauth_access_token != old_token

    flw = db_session.scalar(
        select(DailyFollowerSnapshot).where(
            DailyFollowerSnapshot.account_id == acct.id,
            DailyFollowerSnapshot.snapshot_date == now.date(),
        )
    )
    assert flw is not None

    fb = db_session.scalar(
        select(ElementFeedback).where(ElementFeedback.publish_task_id == past_task.id)
    )
    assert fb is not None

    # Scheduler status endpoint is live
    st_resp = client.get("/api/v1/system/scheduler-status")
    assert st_resp.status_code == 200
    assert "running" in st_resp.json()


def test_critical_2_zero_token_leakage_in_errors_and_responses(client, db_session, monkeypatch):
    """Critical #2: Access tokens must NEVER leak in HTTP error details, refresh errors, or task.error_message."""
    _seed(db_session)
    acct = db_session.scalar(select(Account))
    assert acct is not None

    secret_token = "SUPER_SECRET_THREADS_TOKEN_987654321"
    acct.oauth_access_token = secret_token
    db_session.commit()

    # 1. Direct sanitizer check
    raw = f"ReadTimeout for url 'https://graph.threads.net/v1.0/me?access_token={secret_token}&fields=id'"
    assert secret_token not in sanitize_error_message(raw)
    assert "access_token=***" in sanitize_error_message(raw)

    # 2. Refresh token endpoint returning Graph API error must NOT leak secret_token
    def _mock_client_error(*args, **kwargs):
        def _handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                400,
                json={"error": {"message": "Invalid OAuth access token", "code": 190}},
                request=request,
            )

        return httpx.Client(transport=httpx.MockTransport(_handler))

    monkeypatch.setattr("app.services.threads_publisher.httpx.Client", _mock_client_error)
    resp = client.post(f"/api/v1/accounts/{acct.id}/refresh-token")
    assert resp.status_code == 502
    assert secret_token not in resp.text

    # 3. Network timeout containing full URL with access_token must NOT leak secret_token
    def _mock_client_timeout(*args, **kwargs):
        def _handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectTimeout(f"Timed out calling {request.url}")

        return httpx.Client(transport=httpx.MockTransport(_handler))

    monkeypatch.setattr("app.services.threads_publisher.httpx.Client", _mock_client_timeout)
    resp2 = client.post(f"/api/v1/accounts/{acct.id}/verify")
    assert resp2.status_code == 502
    assert secret_token not in resp2.text

    # 4. Daily followers Graph API failure returns clean 502 without leaking secret_token
    from app.core.config import settings

    monkeypatch.setattr(settings, "threads_publish_dry_run", False)
    monkeypatch.setattr("app.services.analytics.httpx.Client", _mock_client_error)
    resp3 = client.post(
        "/api/v1/analytics/followers/record",
        json={"account_id": acct.id, "dry_run": False},
    )
    assert resp3.status_code == 502
    assert secret_token not in resp3.text


def test_critical_3_remote_pre_retry_idempotency_prevents_duplicate_post(db_session):
    """Critical #3 (SCHED-5): If threads_publish times out AFTER landing on Threads, retry checks remote posts and does NOT republish."""
    _seed(db_session)
    acct = db_session.scalar(select(Account))
    persona = db_session.scalar(select(Persona))
    assert acct is not None and persona is not None

    acct.oauth_access_token = "valid_live_token_abc123456"
    acct.oauth_token_expires_at = datetime.now(timezone.utc) + timedelta(days=30)

    body_text = "he remembered my exact iced matcha order on our second hangout."
    cand = Candidate(
        account_id=acct.id,
        persona_id=persona.id,
        genre="short-story",
        post_type="日常贴",
        body=body_text,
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

    calls = {"create": 0, "publish": 0, "recent": 0}

    def _handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "POST" and path.endswith("/me/threads"):
            calls["create"] += 1
            return httpx.Response(200, json={"id": "container_101"}, request=request)
        if request.method == "GET" and path.endswith("/container_101"):
            return httpx.Response(200, json={"status": "FINISHED"}, request=request)
        if request.method == "POST" and path.endswith("/me/threads_publish"):
            calls["publish"] += 1
            # Simulate response read timeout AFTER Meta actually published the post!
            raise httpx.ReadTimeout(f"Read timed out for {request.url}")
        if request.method == "GET" and path.endswith("/me/threads"):
            calls["recent"] += 1
            return httpx.Response(
                200,
                json={"data": [{"id": "remote_live_post_999", "text": body_text}]},
                request=request,
            )
        return httpx.Response(404, json={}, request=request)

    with httpx.Client(transport=httpx.MockTransport(_handler)) as mock_http:
        result = execute_publish_task(
            db_session,
            task.id,
            dry_run=False,
            http_client=mock_http,
            retry_backoff_seconds=0.0,
        )

    assert result.status == "PUBLISHED"
    assert result.threads_post_id == "remote_live_post_999"
    assert calls["create"] == 1
    assert calls["publish"] == 1
    assert calls["recent"] == 1
