from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from app.models.account import Account, Persona
from app.models.candidate import Candidate
from app.models.memory_engage import PostMemory
from app.models.publish import ElementFeedback, PublishTask
from app.services.seed_loader import load_brand_from_json, load_persona_from_json, load_seed_cases
from app.services.threads_publisher import execute_publish_task, reset_circuit_breakers


def _seed(db):
    reset_circuit_breakers()
    load_brand_from_json(db)
    load_persona_from_json(db)
    load_seed_cases(db)


def _create_published_post(db, account_id: str, persona_id: str, body: str, views: int = 1000, age_days: int = 3) -> PublishTask:
    cand = Candidate(
        account_id=account_id,
        persona_id=persona_id,
        genre="short-story",
        post_type="日常贴",
        body=body,
        review_status="APPROVED",
    )
    db.add(cand)
    db.flush()

    now = datetime.now(timezone.utc)
    task = PublishTask(
        candidate_id=cand.id,
        account_id=account_id,
        scheduled_at=now - timedelta(days=age_days),
        status="SCHEDULED",
    )
    db.add(task)
    db.commit()
    db.refresh(task)

    task = execute_publish_task(db, task.id, dry_run=True, now=now - timedelta(days=age_days))

    fb = ElementFeedback(
        publish_task_id=task.id,
        threads_post_id=task.threads_post_id or "post",
        post_age_days=age_days,
        views=views,
        likes=int(views * 0.05),
        replies=int(views * 0.01),
        reposts=2,
        quotes=1,
        shares=3,
        fetched_at=now,
    )
    db.add(fb)
    db.commit()
    return task


def test_mem_history_import_contradiction_and_deleted_post_memory(client, db_session):
    """PRD-v5.1 MEM-1 ~ MEM-5: Import history, detect contradiction, and keep deleted posts in contradiction check."""
    _seed(db_session)
    acct = db_session.scalar(select(Account))
    assert acct is not None

    # 1. MEM-1: Import history in dry-run (contains "i'm single and honestly working from home in nyc")
    imp_resp = client.post(f"/api/v1/memory/import/{acct.id}?dry_run=true")
    assert imp_resp.status_code == 200
    imp_data = imp_resp.json()
    assert imp_data["imported_count"] == 2

    # 2. MEM-4: Contradictory draft (claims "my boyfriend" + "commute to the office" + "live in la")
    chk_resp = client.post(
        "/api/v1/memory/check-contradictions",
        json={
            "account_id": acct.id,
            "draft_body": "My boyfriend drove me today before I had to commute to the office because we live in LA.",
        },
    )
    assert chk_resp.status_code == 200
    chk = chk_resp.json()
    assert chk["has_contradiction"] is True
    fields = {c["conflict_field"] for c in chk["conflicts"]}
    assert {"relationship_status", "work_mode", "city"}.issubset(fields)

    # 3. MEM-5: Soft-delete the memory entry -> contradiction check MUST still catch it!
    first_mem_id = imp_data["memories"][0]["id"]
    del_resp = client.delete(f"/api/v1/memory/{first_mem_id}?reason=test_delete")
    assert del_resp.status_code == 200
    assert del_resp.json()["is_deleted"] is True

    chk_after = client.post(
        "/api/v1/memory/check-contradictions",
        json={"account_id": acct.id, "draft_body": "My boyfriend bought me coffee this morning."},
    )
    assert chk_after.status_code == 200
    assert chk_after.json()["has_contradiction"] is True
    assert chk_after.json()["conflicts"][0]["is_deleted_post"] is True


def test_engage_comments_reply_approval_memory_and_delete_post(client, db_session):
    """PRD-v5.1 ENGAGE-1 ~ ENGAGE-5: Sync comments, draft reply with QC, approve & send to memory, delete post."""
    _seed(db_session)
    acct = db_session.scalar(select(Account))
    persona = db_session.scalar(select(Persona))
    assert acct is not None and persona is not None

    task = _create_published_post(
        db_session,
        acct.id,
        persona.id,
        "I'm single and my coffee shop barista remembered my order before I even walked in.",
    )

    # 1. ENGAGE-1: Sync comments (dry-run produces 1 normal + 1 skepticism comment)
    sync_resp = client.post(f"/api/v1/engage/posts/{task.id}/comments/sync?dry_run=true")
    assert sync_resp.status_code == 200
    sync_data = sync_resp.json()
    assert sync_data["synced_count"] == 2
    assert sync_data["skepticism_detected"] == 1

    normal_comment = next(c for c in sync_data["comments"] if not c["is_skepticism"])

    # 2. ENGAGE-2: Generate reply draft with QC check
    draft_resp = client.post(f"/api/v1/engage/comments/{normal_comment['id']}/draft-reply")
    assert draft_resp.status_code == 200
    draft_data = draft_resp.json()
    assert draft_data["status"] == "DRAFT_READY"
    assert draft_data["reply_qc_passed"] is True
    assert draft_data["reply_draft"]

    # 3. ENGAGE-3: Approve and send reply -> writes to PostMemory as REPLY
    approve_resp = client.post(
        f"/api/v1/engage/comments/{normal_comment['id']}/approve-reply",
        json={"reply_text": draft_data["reply_draft"], "approved_by": "qa_reviewer", "dry_run": True},
    )
    assert approve_resp.status_code == 200
    approved = approve_resp.json()
    assert approved["status"] == "REPLIED"
    assert approved["approved_by"] == "qa_reviewer"
    assert approved["replied_threads_id"]

    reply_mems = list(
        db_session.scalars(select(PostMemory).where(PostMemory.source_type == "REPLY")).all()
    )
    assert len(reply_mems) == 1
    assert reply_mems[0].body == draft_data["reply_draft"]

    # 4. ENGAGE-5: Delete post requires confirm=True
    bad_del = client.post(
        f"/api/v1/engage/posts/{task.id}/delete",
        json={"reason": "testing", "confirm": False, "dry_run": True},
    )
    assert bad_del.status_code == 422

    ok_del = client.post(
        f"/api/v1/engage/posts/{task.id}/delete",
        json={"reason": "人设口径调整", "confirm": True, "dry_run": True},
    )
    assert ok_del.status_code == 200
    assert ok_del.json()["status"] == "DELETED"
    assert ok_del.json()["memory_marked_deleted"] is True

    # Ensure deleted task cannot be re-published
    repub_resp = client.post(f"/api/v1/publish/tasks/{task.id}/execute?dry_run=true")
    assert repub_resp.status_code == 422


def test_data_followers_median_multiplier_and_pg01_overview(client, db_session):
    """PRD-v5.1 DATA-1, DATA-3~DATA-6 & PG-01: Daily followers, views-first ranking, median multiplier, overview."""
    _seed(db_session)
    acct = db_session.scalar(select(Account))
    persona = db_session.scalar(select(Persona))
    assert acct is not None and persona is not None

    # 1. DATA-1: Record 2 days of followers and verify delta
    d1 = date.today() - timedelta(days=1)
    d2 = date.today()
    r1 = client.post(
        "/api/v1/analytics/followers/record",
        json={"account_id": acct.id, "followers_count": 500, "snapshot_date": d1.isoformat()},
    )
    assert r1.status_code == 200
    assert r1.json()["delta_followers"] is None

    r2 = client.post(
        "/api/v1/analytics/followers/record",
        json={"account_id": acct.id, "followers_count": 542, "snapshot_date": d2.isoformat()},
    )
    assert r2.status_code == 200
    assert r2.json()["delta_followers"] == 42

    # 2. DATA-3 ~ DATA-6: Create 5 posts at age=3d with views [200, 400, 600, 800, 1200] (median = 600)
    for v in (200, 400, 600, 800, 1200):
        _create_published_post(db_session, acct.id, persona.id, f"Story post with {v} views.", views=v, age_days=3)

    posts_resp = client.get("/api/v1/analytics/posts?sort_by=views")
    assert posts_resp.status_code == 200
    pdata = posts_resp.json()
    assert pdata["total_posts"] == 5
    # Default sorted by views desc
    assert pdata["items"][0]["views"] == 1200
    assert pdata["items"][0]["sample_insufficient"] is False
    assert pdata["items"][0]["views_median_ratio"] == 2.0  # 1200 / 600
    assert pdata["items"][0]["engagement_rate"] is not None

    # 3. PG-01 Overview Dashboard
    ov_resp = client.get("/api/v1/overview")
    assert ov_resp.status_code == 200
    ov = ov_resp.json()
    assert ov["published_total_count"] == 5
    assert len(ov["top_posts_by_views"]) == 5
    assert ov["top_posts_by_views"][0]["views"] == 1200
    assert any(a["latest_followers"] == 542 and a["followers_delta"] == 42 for a in ov["account_ratios"])
