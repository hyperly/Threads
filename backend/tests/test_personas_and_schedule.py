from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.services.seed_loader import load_brand_from_json, load_persona_from_json, load_seed_cases


def test_persona_crud_and_publish_schedule_management(client: TestClient, db_session: Session) -> None:
    load_brand_from_json(db_session)
    load_persona_from_json(db_session)
    load_seed_cases(db_session)

    # 1. Create Persona
    create_p = client.post(
        "/api/v1/personas",
        json={
            "persona_id": "persona-sf-alex-02",
            "brand_id": "duet-us",
            "display_name": "Alex / 29岁旧金山工程师 / 理性冷幽默",
            "backstory": "29岁后端工程师，周末攀岩、逛咖啡馆",
            "personality_traits": ["calm", "dry_humor", "observant"],
            "writing_style": {"casing": "all_lowercase"},
            "allowed_genres": ["short-story", "chat-log", "ask"],
            "must_avoid": ["politics"],
            "pr_ratio_cap": 0.3,
        },
    )
    assert create_p.status_code == 201, create_p.text
    p_id = create_p.json()["id"]

    # 2. Update Persona
    upd_p = client.patch(
        f"/api/v1/personas/{p_id}",
        json={"display_name": "Alex / 旧金山工程师（更新）", "pr_ratio_cap": 0.4},
    )
    assert upd_p.status_code == 200
    assert upd_p.json()["name"] == "Alex / 旧金山工程师（更新）"
    assert upd_p.json()["pr_ratio_cap"] == 0.4

    # 3. Delete unused Persona cleanly
    del_p = client.delete(f"/api/v1/personas/{p_id}")
    assert del_p.status_code == 200
    assert del_p.json()["deleted"] is True

    # 4. Schedule a post with explicit scheduled_at, view enriched task, reschedule, then cancel
    plan = client.post(
        "/api/v1/generations/plan",
        json={"genre": "short-story", "topic": "schedule test", "want_pr": False, "seed": 88},
    ).json()
    cand_id = client.post(
        "/api/v1/generations/execute",
        json={"plan": plan, "render_asset": False, "persist": True},
    ).json()["candidate"]["id"]

    target_time = (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()
    app_resp = client.post(
        f"/api/v1/candidates/{cand_id}/approve",
        json={"product_check_confirmed": True, "schedule_publish": True, "scheduled_at": target_time},
    )
    assert app_resp.status_code == 200
    task_id = app_resp.json()["publish_task"]["id"]

    tasks = client.get("/api/v1/publish/tasks", params={"status": "SCHEDULED"}).json()
    matched = next(t for t in tasks if t["id"] == task_id)
    assert len(matched["candidate_body"]) > 0
    assert matched["account_handle"].startswith("@")

    # Reschedule
    new_time = (datetime.now(timezone.utc) + timedelta(hours=6)).isoformat()
    resched = client.patch(f"/api/v1/publish/tasks/{task_id}", json={"scheduled_at": new_time})
    assert resched.status_code == 200

    # Cancel scheduled task
    cancel = client.delete(f"/api/v1/publish/tasks/{task_id}")
    assert cancel.status_code == 200
    assert cancel.json()["deleted"] is True
