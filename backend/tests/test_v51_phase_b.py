from datetime import datetime, timedelta, timezone

import httpx
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.publish import PublishTask
from app.services.seed_loader import load_brand_from_json, load_persona_from_json, load_seed_cases
from app.services.threads_publisher import execute_publish_task, reset_circuit_breakers


def _create_approved_candidate(client: TestClient, seed: int) -> str:
    plan = client.post(
        "/api/v1/generations/plan",
        json={"genre": "short-story", "topic": f"phase b topic {seed}", "want_pr": False, "seed": seed},
    ).json()
    cand_id = client.post(
        "/api/v1/generations/execute",
        json={"plan": plan, "render_asset": False, "persist": True},
    ).json()["candidate"]["id"]
    app_r = client.post(
        f"/api/v1/candidates/{cand_id}/approve",
        json={"product_check_confirmed": True, "schedule_publish": False},
    )
    assert app_r.status_code == 200
    return cand_id


def test_sched5_idempotency_and_calendar_and_recommend_slot(client: TestClient, db_session: Session) -> None:
    reset_circuit_breakers()
    load_brand_from_json(db_session)
    load_persona_from_json(db_session)
    load_seed_cases(db_session)

    cand_id = _create_approved_candidate(client, seed=301)

    # SCHED-5: Submit same publish task 3 times -> must return the exact same single task
    target_dt = (datetime.now(timezone.utc) + timedelta(hours=2)).replace(minute=0, second=0, microsecond=0).isoformat()
    ids = []
    for _ in range(3):
        r = client.post(
            "/api/v1/publish/tasks",
            json={"candidate_id": cand_id, "scheduled_at": target_dt, "apply_jitter": True},
        )
        assert r.status_code == 201
        ids.append(r.json()["id"])
    assert len(set(ids)) == 1
    task_id = ids[0]

    # Executing an already published task twice must be idempotent (same threads_post_id)
    t1 = execute_publish_task(db_session, task_id, dry_run=True)
    assert t1.status == "PUBLISHED"
    first_post_id = t1.threads_post_id
    t2 = execute_publish_task(db_session, task_id, dry_run=True)
    assert t2.threads_post_id == first_post_id

    # SCHED-1 recommend-slot & SCHED-2 calendar swimlanes
    slot = client.get("/api/v1/publish/recommend-slot", params={"account_id": "threads_oauth_acc_8821"})
    assert slot.status_code == 200
    assert slot.json()["jitter_minutes"] != 0

    cal = client.get("/api/v1/publish/calendar", params={"days": 7})
    assert cal.status_code == 200
    cal_data = cal.json()
    assert len(cal_data["dates"]) == 7
    assert len(cal_data["lanes"]) >= 1
    assert cal_data["lanes"][0]["weekly_daily_posts"] >= 1


def test_sched6_network_retry_and_expired_no_backfill(client: TestClient, db_session: Session) -> None:
    reset_circuit_breakers()
    load_brand_from_json(db_session)
    load_persona_from_json(db_session)
    load_seed_cases(db_session)

    # 1. Expired task (past latest_publish_at) -> EXPIRED, never published
    cand_exp = _create_approved_candidate(client, seed=302)
    r_exp = client.post(
        "/api/v1/publish/tasks",
        json={
            "candidate_id": cand_exp,
            "scheduled_at": (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat(),
            "latest_publish_at": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),
            "apply_jitter": False,
        },
    )
    assert r_exp.status_code == 201
    exp_res = execute_publish_task(db_session, r_exp.json()["id"], dry_run=True)
    assert exp_res.status == "EXPIRED"
    assert exp_res.threads_post_id is None

    # 2. Network error twice then succeeds on 3rd attempt (max_retries=3)
    cand_retry = _create_approved_candidate(client, seed=303)
    r_ret = client.post(
        "/api/v1/publish/tasks",
        json={"candidate_id": cand_retry, "apply_jitter": False},
    )
    task_id = r_ret.json()["id"]

    attempts = {"count": 0}

    def _flaky_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1.0/me/threads":
            attempts["count"] += 1
            if attempts["count"] <= 2:
                raise httpx.ConnectError("simulated transient network drop")
            return httpx.Response(200, json={"id": "cont_retry_ok"})
        if request.url.path == "/v1.0/cont_retry_ok":
            return httpx.Response(200, json={"status": "FINISHED"})
        if request.url.path == "/v1.0/me/threads_publish":
            return httpx.Response(200, json={"id": "post_retry_ok"})
        return httpx.Response(200, json={})

    flaky_client = httpx.Client(transport=httpx.MockTransport(_flaky_handler))
    res = execute_publish_task(db_session, task_id, dry_run=False, http_client=flaky_client)
    flaky_client.close()
    assert res.status == "PUBLISHED"
    assert res.threads_post_id == "post_retry_ok"
    assert res.retry_count == 2
