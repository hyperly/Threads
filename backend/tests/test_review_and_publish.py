from datetime import datetime, timedelta, timezone

import httpx
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.candidate import Candidate
from app.models.case import CaseElement, ReferenceCase
from app.models.publish import PublishTask
from app.services.seed_loader import load_brand_from_json, load_persona_from_json, load_seed_cases
from app.services.threads_publisher import execute_publish_task, reset_circuit_breakers


def _create_pending_candidate(client: TestClient, db: Session, *, seed: int = 10) -> str:
    plan_resp = client.post(
        "/api/v1/generations/plan",
        json={
            "brand_id": "duet-us",
            "persona_key": "persona-ny-maya-01",
            "genre": "short-story",
            "topic": f"weekend coffee {seed}",
            "want_pr": True,
            "fit_point": "muay thai",
            "seed": seed,
        },
    )
    assert plan_resp.status_code == 200
    exec_resp = client.post(
        "/api/v1/generations/execute",
        json={"plan": plan_resp.json(), "render_asset": False, "persist": True},
    )
    assert exec_resp.status_code == 200
    return exec_resp.json()["candidate"]["id"]


def test_review_deck_rv3_approve_and_rv1_rv2_reject(client: TestClient, db_session: Session) -> None:
    load_brand_from_json(db_session)
    load_persona_from_json(db_session)
    load_seed_cases(db_session)

    cand_id = _create_pending_candidate(client, db_session, seed=1)

    # 1. Three-column review deck
    deck_resp = client.get(f"/api/v1/candidates/{cand_id}/review-deck")
    assert deck_resp.status_code == 200
    deck = deck_resp.json()
    assert len(deck["left_column"]["reference_cases"]) >= 1
    assert deck["middle_column"]["char_count"] <= 500
    assert len(deck["right_column"]["element_breakdown"]) >= 1

    # 2. RV-3: Enforce product check confirmation when needs_product_check=True
    cand = db_session.get(Candidate, cand_id)
    assert cand is not None
    cand.needs_product_check = True
    db_session.commit()

    blocked_approve = client.post(
        f"/api/v1/candidates/{cand_id}/approve",
        json={"product_check_confirmed": False, "schedule_publish": True},
    )
    assert blocked_approve.status_code == 422

    ok_approve = client.post(
        f"/api/v1/candidates/{cand_id}/approve",
        json={"product_check_confirmed": True, "schedule_publish": True},
    )
    assert ok_approve.status_code == 200
    assert ok_approve.json()["candidate"]["review_status"] == "APPROVED"
    assert ok_approve.json()["publish_task"]["status"] == "SCHEDULED"

    # 3. RV-1 & RV-2: Reject 3 times on same element -> triggers constraint suggestion
    target_elem_id = deck["right_column"]["element_breakdown"][0]["element_id"]
    for i in range(3):
        c_id = _create_pending_candidate(client, db_session, seed=20 + i)
        # Missing target element/constraint must fail (RV-1)
        if i == 0:
            bad_rej = client.post(f"/api/v1/candidates/{c_id}/reject", json={"category": "AI 味"})
            assert bad_rej.status_code == 422

        rej_resp = client.post(
            f"/api/v1/candidates/{c_id}/reject",
            json={
                "category": "植入生硬",
                "target_element_id": target_elem_id,
                "detail": f"第 {i + 1} 次打回测试",
            },
        )
        assert rej_resp.status_code == 200
        if i == 2:
            assert rej_resp.json()["constraint_suggestion_triggered"] is True

    elem = db_session.get(CaseElement, target_elem_id)
    assert elem is not None
    assert elem.reject_count == 3
    assert len(elem.pending_constraint_suggestions) == 1


def test_threads_official_api_publish_token_refresh_cl19_and_429_circuit_breaker(
    client: TestClient,
    db_session: Session,
) -> None:
    reset_circuit_breakers()
    load_brand_from_json(db_session)
    load_persona_from_json(db_session)
    load_seed_cases(db_session)

    cand_id = _create_pending_candidate(client, db_session, seed=55)
    approve_resp = client.post(
        f"/api/v1/candidates/{cand_id}/approve",
        json={"product_check_confirmed": True, "schedule_publish": True},
    )
    assert approve_resp.status_code == 200
    task_id = approve_resp.json()["publish_task"]["id"]

    # Expire token within 1 day to verify auto-refresh
    cand = db_session.get(Candidate, cand_id)
    assert cand is not None and cand.account_id is not None
    account = db_session.get(Account, cand.account_id)
    assert account is not None
    account.oauth_token_expires_at = datetime.now(timezone.utc) + timedelta(hours=12)
    db_session.commit()

    calls: list[str] = []

    def _mock_handler(request: httpx.Request) -> httpx.Response:
        calls.append(f"{request.method} {request.url.path}")
        if request.url.path == "/refresh_access_token":
            return httpx.Response(200, json={"access_token": "new_long_token_xyz", "expires_in": 5184000})
        if request.url.path == "/v1.0/me/threads":
            return httpx.Response(200, json={"id": "container_999"})
        if request.url.path == "/v1.0/container_999":
            return httpx.Response(200, json={"status": "FINISHED"})
        if request.url.path == "/v1.0/me/threads_publish":
            return httpx.Response(200, json={"id": "post_888"})
        return httpx.Response(404, json={"error": "not found"})

    mock_client = httpx.Client(transport=httpx.MockTransport(_mock_handler))
    published_task = execute_publish_task(db_session, task_id, dry_run=False, http_client=mock_client)
    mock_client.close()

    assert published_task.status == "PUBLISHED"
    assert published_task.threads_container_id == "container_999"
    assert published_task.threads_post_id == "post_888"
    assert "/refresh_access_token" in calls[0]

    # Verify CL-19 usage counts incremented after publication
    db_session.refresh(account)
    assert account.oauth_access_token == "new_long_token_xyz"
    first_ref = cand.references_data[0]
    elem = db_session.get(CaseElement, first_ref["element_id"])
    ref_case = db_session.get(ReferenceCase, first_ref["case_id"])
    assert elem is not None and elem.use_count == 1
    assert ref_case is not None and ref_case.usage_count == 1

    # Test 429 Too Many Requests circuit breaker
    cand_id_2 = _create_pending_candidate(client, db_session, seed=56)
    app2 = client.post(
        f"/api/v1/candidates/{cand_id_2}/approve",
        json={"product_check_confirmed": True, "schedule_publish": True},
    )
    task_id_2 = app2.json()["publish_task"]["id"]

    def _rate_limit_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, text="Too Many Requests")

    rl_client = httpx.Client(transport=httpx.MockTransport(_rate_limit_handler))
    failed_task = execute_publish_task(db_session, task_id_2, dry_run=False, http_client=rl_client)
    rl_client.close()
    assert failed_task.status == "FAILED"
    assert "429" in (failed_task.error_message or "")

    # Subsequent publish attempt during 2h circuit breaker window must be blocked immediately
    t3 = PublishTask(
        candidate_id=cand_id_2,
        account_id=account.id,
        scheduled_at=datetime.now(timezone.utc),
        status="SCHEDULED",
    )
    db_session.add(t3)
    db_session.commit()
    blocked_task = execute_publish_task(db_session, t3.id, dry_run=True)
    assert blocked_task.status == "FAILED"
    assert "熔断" in (blocked_task.error_message or "")
    reset_circuit_breakers()
