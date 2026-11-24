from datetime import datetime, timedelta, timezone

import httpx
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.case import CaseAdmissionAudit, ReferenceCase
from app.models.publish import PublishTask
from app.services.analytics import collect_due_insights, collect_insights_for_task
from app.services.seed_loader import load_brand_from_json, load_persona_from_json, load_seed_cases
from app.services.threads_publisher import execute_publish_task, reset_circuit_breakers


def _publish_one_post(client: TestClient, db: Session, *, seed: int) -> tuple[str, str, list[str]]:
    plan_resp = client.post(
        "/api/v1/generations/plan",
        json={
            "brand_id": "duet-us",
            "persona_key": "persona-ny-maya-01",
            "genre": "short-story",
            "topic": f"analytics story {seed}",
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
    cand = exec_resp.json()["candidate"]
    cand_id = cand["id"]
    element_ids = [r["element_id"] for r in cand["references_data"]]

    app_resp = client.post(
        f"/api/v1/candidates/{cand_id}/approve",
        json={"product_check_confirmed": True, "schedule_publish": True},
    )
    assert app_resp.status_code == 200
    task_id = app_resp.json()["publish_task"]["id"]

    pub_task = execute_publish_task(db, task_id, dry_run=True)
    assert pub_task.status == "PUBLISHED"
    assert pub_task.threads_post_id is not None
    return task_id, pub_task.threads_post_id, element_ids


def test_d1_d3_d7_insights_collection_and_element_score(client: TestClient, db_session: Session) -> None:
    reset_circuit_breakers()
    load_brand_from_json(db_session)
    load_persona_from_json(db_session)
    load_seed_cases(db_session)

    task_id, post_id, element_ids = _publish_one_post(client, db_session, seed=101)

    # Simulate live Threads Graph API response for D1 and D3
    def _insights_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == f"/v1.0/{post_id}/insights"
        return httpx.Response(
            200,
            json={
                "data": [
                    {"name": "views", "values": [{"value": 1000}]},
                    {"name": "likes", "values": [{"value": 50}]},
                    {"name": "replies", "values": [{"value": 10}]},
                    {"name": "reposts", "values": [{"value": 5}]},
                    {"name": "quotes", "values": [{"value": 2}]},
                ]
            },
        )

    mock_client = httpx.Client(transport=httpx.MockTransport(_insights_handler))
    fb_d1 = collect_insights_for_task(db_session, task_id, 1, dry_run=False, http_client=mock_client)
    mock_client.close()
    assert fb_d1.views == 1000
    assert fb_d1.likes == 50
    assert fb_d1.replies == 10

    # Fast-forward published_at by 4 days and run batch collector -> should collect D3 only (D1 already exists)
    task = db_session.get(PublishTask, task_id)
    assert task is not None
    task.published_at = datetime.now(timezone.utc) - timedelta(days=4)
    db_session.commit()

    batch = collect_due_insights(db_session, dry_run=True)
    assert batch.collected_count == 1
    assert batch.records[0].post_age_days == 3

    # Verify element analytics board uses latest snapshot (D3), not D1+D3 sum
    board_resp = client.get("/api/v1/analytics/elements")
    assert board_resp.status_code == 200
    board = board_resp.json()
    assert board["total_elements"] == 23
    assert board["total_published_posts"] == 1

    first_elem_id = element_ids[0]
    elem_row = next(item for item in board["items"] if item["element_id"] == first_elem_id)
    assert elem_row["use_count"] == 1
    assert elem_row["total_views"] == batch.records[0].views
    expected_score = round(
        (batch.records[0].views * 0.1 + batch.records[0].likes * 1.0 + batch.records[0].replies * 2.0) / 1,
        2,
    )
    assert elem_row["element_score"] == expected_score


def test_fb3_skepticism_warning_and_fb4_review_writeback(client: TestClient, db_session: Session) -> None:
    reset_circuit_breakers()
    load_brand_from_json(db_session)
    load_persona_from_json(db_session)
    load_seed_cases(db_session)

    # Publish 2 posts using overlapping elements (clear cooldown on skeleton between posts)
    t1, post1, elems1 = _publish_one_post(client, db_session, seed=201)
    # Clear cooldown on all reference cases so second post can reuse same skeleton for FB-3 test
    for c in db_session.query(ReferenceCase).all():
        c.last_used_at = None
    db_session.commit()
    t2, post2, _ = _publish_one_post(client, db_session, seed=201)

    # Report skepticism on post1 (count=1, no warning yet)
    r1 = client.post(
        "/api/v1/feedbacks/skepticism",
        json={"publish_task_id": t1, "comment_excerpt": "looks like an ad"},
    )
    assert r1.status_code == 200
    assert r1.json()["warning_triggered_element_ids"] == []

    # Report skepticism on post2 (count=2 -> warning triggered!)
    r2 = client.post(
        "/api/v1/feedbacks/skepticism",
        json={"threads_post_id": post2, "comment_excerpt": "AI written vibes"},
    )
    assert r2.status_code == 200
    assert len(r2.json()["warning_triggered_element_ids"]) >= 1

    # FB-4: Write biweekly review conclusion back to the skeleton case
    target_case_id = elems1[0].rsplit("-E", 1)[0]
    wb_resp = client.post(
        f"/api/v1/analytics/cases/{target_case_id}/review-conclusion",
        json={
            "review_date": "2026-11-23",
            "evidence_post_ids": [post1, post2],
            "new_constraints": ["PR 贴中段提及品牌时需加入更具体的现场细节以降低广告感"],
            "resolved_element_ids": [elems1[0]],
            "operator": "lead-editor",
            "summary_note": "首期双周复盘结论写回",
        },
    )
    assert wb_resp.status_code == 200
    wb_data = wb_resp.json()
    assert any("2026-11-23 复盘" in c and post1 in c for c in wb_data["constraints"])

    # Verify audit record persisted
    audit = db_session.get(CaseAdmissionAudit, wb_data["audit_id"])
    assert audit is not None
    assert audit.action == "REVIEW_WRITEBACK"
