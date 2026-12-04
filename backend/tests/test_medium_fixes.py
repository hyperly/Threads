from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import select, text

from app.models.account import Account, Persona
from app.models.candidate import Candidate
from app.models.case import InsertionLanguageSample
from app.models.market import MetaAppConfig
from app.models.publish import PublishTask
from app.schemas.generation import GenerationExecuteRequest, GenerationPlanRequest
from app.services.analytics import collect_insights_for_task
from app.services.assembly import build_generation_plan
from app.services.generation_service import execute_generation_plan
from app.services.seed_loader import load_brand_from_json, load_persona_from_json, load_seed_cases
from app.services.threads_publisher import execute_publish_task, reset_circuit_breakers


def _seed(db):
    reset_circuit_breakers()
    load_brand_from_json(db)
    load_persona_from_json(db)
    load_seed_cases(db)


def test_medium_5_credentials_encrypted_at_rest(db_session):
    """Issue #5: Account.oauth_access_token and MetaAppConfig.threads_app_secret are Fernet-encrypted in DB."""
    _seed(db_session)
    acct = db_session.scalar(select(Account))
    assert acct is not None

    plain_token = "th_live_secret_token_alpha_12345"
    acct.oauth_access_token = plain_token
    cfg = MetaAppConfig(id="default", threads_app_id="123456", threads_app_secret="meta_super_secret_xyz")
    db_session.add(cfg)
    db_session.commit()

    # Raw SQL column values must be encrypted with enc:v1: prefix
    raw_token = db_session.execute(
        text("SELECT oauth_access_token FROM accounts WHERE id = :id"), {"id": acct.id}
    ).scalar_one()
    raw_secret = db_session.execute(
        text("SELECT threads_app_secret FROM meta_app_configs WHERE id = 'default'")
    ).scalar_one()

    assert raw_token.startswith("enc:v1:")
    assert plain_token not in raw_token
    assert raw_secret.startswith("enc:v1:")
    assert "meta_super_secret_xyz" not in raw_secret

    # ORM reads transparently decrypt back to plaintext
    db_session.expire_all()
    acct_reloaded = db_session.get(Account, acct.id)
    cfg_reloaded = db_session.get(MetaAppConfig, "default")
    assert acct_reloaded is not None and acct_reloaded.oauth_access_token == plain_token
    assert cfg_reloaded is not None and cfg_reloaded.threads_app_secret == "meta_super_secret_xyz"


def test_medium_6_deleted_publish_task_cannot_be_rescheduled_or_hard_deleted(client, db_session):
    """Issue #6: DELETED tasks are protected from PATCH reschedule and DELETE hard removal."""
    _seed(db_session)
    acct = db_session.scalar(select(Account))
    persona = db_session.scalar(select(Persona))
    assert acct is not None and persona is not None

    cand = Candidate(
        account_id=acct.id,
        persona_id=persona.id,
        genre="short-story",
        post_type="日常贴",
        body="a short story that will be deleted.",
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

    execute_publish_task(db_session, task.id, dry_run=True)

    del_resp = client.post(
        f"/api/v1/engage/posts/{task.id}/delete",
        json={"reason": "合规调整", "confirm": True, "dry_run": True},
    )
    assert del_resp.status_code == 200

    # PATCH reschedule -> 409 Conflict
    patch_resp = client.patch(
        f"/api/v1/publish/tasks/{task.id}",
        json={"scheduled_at": (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()},
    )
    assert patch_resp.status_code == 409

    # DELETE hard delete -> 409 Conflict
    hard_del_resp = client.delete(f"/api/v1/publish/tasks/{task.id}")
    assert hard_del_resp.status_code == 409


def test_medium_7_per_account_weekly_pr_cap_and_medium_8_insertion_sample_rotation(db_session):
    """Issue #7 (per-account PR cap) & Issue #8 (InsertionLanguageSample.use_count increments on execute)."""
    _seed(db_session)
    acct_a = db_session.scalar(select(Account))
    persona_a = db_session.scalar(select(Persona))
    assert acct_a is not None and persona_a is not None

    # Create Account B & Persona B
    acct_b = Account(
        handle="@second_account_b",
        display_name="Account B",
        oauth_access_token="token_account_b_123456",
        oauth_token_expires_at=datetime.now(timezone.utc) + timedelta(days=60),
        status="ACTIVE",
    )
    db_session.add(acct_b)
    db_session.flush()
    persona_b = Persona(
        persona_key="persona-account-b",
        brand_id="duet-us",
        account_id=acct_b.id,
        confirmation_status="confirmed",
        name="Persona B",
        allowed_genres=["short-story", "chat-log", "ask"],
        pr_ratio_cap=0.35,
    )
    db_session.add(persona_b)

    # Add an insertion sample to verify use_count increments
    il = InsertionLanguageSample(
        sample_id="IL-099",
        brand_source="Duet",
        is_team_template=True,
        excerpt="matched on the purple smiley app over coffee.",
        mention_pattern="隐晦称呼",
        use_count=0,
    )
    db_session.add(il)

    # Fill Account A with 10 PR candidates in last 7 days (exceeding cap)
    for i in range(10):
        db_session.add(
            Candidate(
                account_id=acct_a.id,
                persona_id=persona_a.id,
                genre="short-story",
                post_type="PR贴",
                body=f"PR post {i}",
                review_status="APPROVED",
            )
        )
    db_session.commit()

    # Account A should be downgraded to 日常贴 due to its own PR cap
    plan_a = build_generation_plan(
        db_session,
        GenerationPlanRequest(
            persona_key=persona_a.persona_key,
            genre="short-story",
            topic="matcha",
            want_pr=True,
            fit_point="iced matcha",
            seed=10,
        ),
    )
    assert plan_a.post_type == "日常贴"
    assert plan_a.weekly_pr_used == 10

    # Account B must NOT be affected by Account A's PR count!
    plan_b = build_generation_plan(
        db_session,
        GenerationPlanRequest(
            persona_key=persona_b.persona_key,
            genre="short-story",
            topic="matcha",
            want_pr=True,
            fit_point="iced matcha",
            seed=10,
        ),
    )
    assert plan_b.post_type == "PR贴"
    assert plan_b.weekly_pr_used == 0
    assert plan_b.insertion_sample is not None
    assert plan_b.insertion_sample["sample_id"] == "IL-099"

    # Executing plan_b must increment IL-099.use_count and set last_used_at
    exec_res = execute_generation_plan(
        db_session,
        GenerationExecuteRequest(plan=plan_b, render_asset=False, persist=True),
    )
    assert exec_res.gate_report.passed is True
    db_session.refresh(il)
    assert il.use_count == 1
    assert il.last_used_at is not None


def test_medium_9_insights_includes_shares_and_keeps_missing_views_null(db_session):
    """Issue #9 (DATA-2): Request shares metric and keep unavailable views/shares as None, never 0."""
    _seed(db_session)
    acct = db_session.scalar(select(Account))
    persona = db_session.scalar(select(Persona))
    assert acct is not None and persona is not None

    cand = Candidate(
        account_id=acct.id,
        persona_id=persona.id,
        genre="short-story",
        post_type="日常贴",
        body="testing nullable views and shares.",
        review_status="APPROVED",
    )
    db_session.add(cand)
    db_session.flush()
    task = PublishTask(
        candidate_id=cand.id,
        account_id=acct.id,
        scheduled_at=datetime.now(timezone.utc) - timedelta(days=2),
        published_at=datetime.now(timezone.utc) - timedelta(days=2),
        threads_post_id="live_post_insights_test",
        status="PUBLISHED",
    )
    db_session.add(task)
    db_session.commit()

    captured_metrics_param = {"metric": ""}

    def _handler(request: httpx.Request) -> httpx.Response:
        captured_metrics_param["metric"] = request.url.params.get("metric", "")
        # Simulate Meta API returning likes + shares, omitting views (under development)
        return httpx.Response(
            200,
            json={
                "data": [
                    {"name": "likes", "values": [{"value": 25}]},
                    {"name": "shares", "values": [{"value": 7}]},
                ]
            },
            request=request,
        )

    with httpx.Client(transport=httpx.MockTransport(_handler)) as mock_http:
        fb = collect_insights_for_task(db_session, task.id, 1, dry_run=False, http_client=mock_http)

    assert "shares" in captured_metrics_param["metric"]
    assert fb.views is None  # Unavailable -> None, NOT 0!
    assert fb.likes == 25
    assert fb.shares == 7
