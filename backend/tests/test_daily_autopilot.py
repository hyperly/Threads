"""Regression & end-to-end tests for the standalone AI Daily-Life Autopilot module."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.tenancy import tenant_context
from app.models.account import Account, Persona
from app.models.autopilot import HotTopic, PersonaFact
from app.models.brand import Brand
from app.models.candidate import Candidate
from app.models.publish import PublishTask
from app.schemas.generation import GeneratedDraft, GenerationPlan
from app.services.daily_autopilot import run_autopilot_tick
from app.services.hot_topics import classify_topic_safety
from app.services.life_bible_and_facts import (
    run_daily_life_consistency_checks,
    sync_canon_facts_from_life_bible,
)
from app.services.llm_provider import RuleBasedMockLLMProvider
from app.services.quality_gate import run_quality_gate_pipeline


def _seed_account_and_persona(db: Session, *, suffix: str = "1") -> tuple[Account, Persona, Brand]:
    brand = db.scalar(select(Brand).where(Brand.brand_id == f"brand_daily_{suffix}"))
    if brand is None:
        brand = Brand(
            brand_id=f"brand_daily_{suffix}",
            name="Mora",
            market="US",
            category="Dating app",
            approved_aliases=["Mora"],
            forbidden_competitors=["Bumble", "Hinge"],
            version=1,
        )
        db.add(brand)

    acc = Account(
        handle=f"daily_maya_{suffix}",
        display_name=f"Maya Daily {suffix}",
        timezone="America/New_York",
        status="ACTIVE",
        autopilot_mode="review_required",
        schedule_config={"posts_per_day": 1, "window_start": "19:00", "window_end": "21:00", "randomize_in_window": True},
    )
    db.add(acc)
    db.flush()

    persona = Persona(
        persona_key=f"persona_daily_maya_{suffix}",
        name=f"Maya NYC {suffix}",
        account_id=acc.id,
        backstory="28yo freelance illustrator living in Brooklyn with an orange cat named Miso.",
        personality_traits=["observant", "dry_humor", "warm"],
        writing_style={"casing": "all_lowercase"},
        must_avoid_topics=["politics", "crypto"],
        allowed_genres=["short-story", "ask"],
        life_bible={
            "canon": [
                {"key": "city", "category": "location", "value": "Brooklyn, NYC", "locked": True},
                {"key": "job", "category": "work", "value": "freelance illustrator", "locked": True},
                {"key": "pet", "category": "pet", "value": "orange cat named Miso", "locked": True},
                {"key": "relationship_status", "category": "relationship", "value": "single", "locked": True},
            ],
            "pillars": [
                {"key": "bookstores_city", "label": "Coffee & Walks", "weight": 0.5},
                {"key": "design_work", "label": "Illustrator Life", "weight": 0.5},
            ],
            "voice": {
                "casing": "all_lowercase",
                "signature_phrases": [{"text": "honestly", "max_per_5_posts": 1}],
                "banned_words": ["game changer", "life hack"],
            },
        },
    )
    db.add(persona)
    db.commit()
    db.refresh(acc)
    db.refresh(persona)
    db.refresh(brand)
    synced = sync_canon_facts_from_life_bible(db, persona)
    assert synced == 4
    db.commit()
    return acc, persona, brand


def _daily_plan(brand: Brand, persona: Persona, acc: Account) -> GenerationPlan:
    return GenerationPlan(
        plan_id="plan-daily-test",
        brand_id=brand.brand_id,
        persona_id=persona.id,
        persona_key=persona.persona_key,
        account_id=acc.id,
        genre="short-story",
        topic="daily life",
        skeleton_case_id="",
        skeleton_usage_scope="主体",
        skeleton_valence="正向",
        skeleton_insertion="允许",
        post_type="日常贴",
        embed_carrier="无",
        is_concept=True,
        weekly_pr_cap=4,
        weekly_pr_used=0,
        elements=[],
        inherited_constraints=[],
    )


def test_daily_life_qc_decoupled_from_dating_and_blocks_brand_mentions(db_session: Session) -> None:
    acc, persona, brand = _seed_account_and_persona(db_session, suffix="qc")
    plan = _daily_plan(brand, persona, acc)
    provider = RuleBasedMockLLMProvider()

    # Pure daily-life post with ZERO dating cases passes QC when lane="daily_life"
    draft_ok = GeneratedDraft(
        body="bought an $8 iced oat latte in brooklyn and now i'm pretending it's a business expense",
        embed_carrier="无",
        references=[],
        is_concept=True,
        needs_product_check=False,
    )
    final_ok, rep_ok = run_quality_gate_pipeline(
        db_session, draft_ok, plan, brand, persona, provider, allow_rewrite=False, lane="daily_life"
    )
    assert rep_ok.passed is True
    assert final_ok.body == draft_ok.body

    # Mentioning a dating app or brand in daily_life lane is blocked by BRAND-0
    draft_brand = GeneratedDraft(
        body="honestly bumble and hinge are exhausting today, just wanted coffee",
        embed_carrier="无",
        references=[],
        is_concept=True,
        needs_product_check=False,
    )
    _final_brand, rep_brand = run_quality_gate_pipeline(
        db_session, draft_brand, plan, brand, persona, provider, allow_rewrite=False, lane="daily_life"
    )
    assert rep_brand.passed is False
    failed_rules = {c.rule_id for c in rep_brand.checks if not c.passed}
    assert "BRAND-0" in failed_rules


def test_consistency_checks_catch_canon_conflict_setting_change_and_weekday_mismatch(db_session: Session) -> None:
    acc, persona, _brand = _seed_account_and_persona(db_session, suffix="cons")

    # Tuesday Dec 8, 2026 18:30 EST
    tuesday_evening = datetime(2026, 12, 8, 23, 30, tzinfo=timezone.utc)

    # CONS-1: Cat-only persona claiming "my dog"
    chk_pet = run_daily_life_consistency_checks(
        db_session,
        persona=persona,
        account=acc,
        body="took my dog out for a long walk in the rain today",
        scheduled_dt=tuesday_evening,
    )
    assert chk_pet["risk_level"] == "high"
    assert any(c["rule_id"] == "CONS-1" and not c["passed"] for c in chk_pet["checks"])

    # CONS-1: NYC persona claiming to live in Austin
    chk_city = run_daily_life_consistency_checks(
        db_session,
        persona=persona,
        account=acc,
        body="honestly i love that i live in austin now, tacos everywhere",
        scheduled_dt=tuesday_evening,
    )
    assert chk_city["risk_level"] == "high"
    assert any(c["rule_id"] == "CONS-1" and not c["passed"] for c in chk_city["checks"])

    # CONS-3: Long-term setting mutation ("moving to seattle") -> medium risk warning
    chk_move = run_daily_life_consistency_checks(
        db_session,
        persona=persona,
        account=acc,
        body="seriously thinking about moving to seattle next spring ngl",
        scheduled_dt=tuesday_evening,
    )
    assert chk_move["risk_level"] == "medium"
    assert any(c["rule_id"] == "CONS-3" and not c["passed"] for c in chk_move["checks"])

    # CONS-4: Saying "happy friday" on Tuesday evening
    chk_day = run_daily_life_consistency_checks(
        db_session,
        persona=persona,
        account=acc,
        body="happy friday everyone finally survived this week",
        scheduled_dt=tuesday_evening,
    )
    assert chk_day["risk_level"] == "high"
    assert any(c["rule_id"] == "CONS-4" and not c["passed"] for c in chk_day["checks"])


def test_hot_topic_safety_classifier_blocks_redlines() -> None:
    safety_bad, _cat_bad = classify_topic_safety("Massive earthquake hits coast with casualties", "")
    assert safety_bad == "blocked"

    safety_pol, _cat_pol = classify_topic_safety("Presidential election debate heats up", "")
    assert safety_pol == "blocked"

    safety_ok, cat_ok = classify_topic_safety("Iced matcha prices hit $9 at neighborhood cafes", "Coffee lovers react")
    assert safety_ok == "safe"
    assert cat_ok in {"food_lifestyle", "food", "lifestyle", "culture"}


def test_full_autopilot_api_lifecycle_verbatim_save_swap_confirm_publish_and_discard(
    client: TestClient, db_session: Session
) -> None:
    acc, persona, _brand = _seed_account_and_persona(db_session, suffix="e2e")

    # 1. Life Bible draft + facts list
    r_draft = client.post(f"/api/v1/personas/{persona.id}/life-bible/draft")
    assert r_draft.status_code == 200
    assert "canon" in r_draft.json()["life_bible"]

    r_facts = client.get(f"/api/v1/personas/{persona.id}/facts")
    assert r_facts.status_code == 200
    assert len(r_facts.json()) == 4  # synced from canon

    # 2. Manual hot topic entry
    r_hot = client.post(
        "/api/v1/hot-topics",
        json={"title": "Neighborhood iced coffee craze", "summary": "Everyone talking about $8 iced lattes", "market": "US"},
    )
    assert r_hot.status_code == 201
    hot_id = r_hot.json()["id"]
    assert r_hot.json()["safety_level"] == "safe"

    # 3. Generate daily-life autopilot slot (primary + backup + AWAITING_APPROVAL task)
    r_gen = client.post(
        "/api/v1/autopilot/run",
        json={"account_id": acc.id, "hot_topic_id": hot_id},
    )
    assert r_gen.status_code == 201
    slot = r_gen.json()
    assert slot["status"] == "AWAITING_APPROVAL"
    assert slot["candidate"]["lane"] == "daily_life"
    assert slot["candidate"]["topic_source"] == "hot_topic"
    assert len(slot["backups"]) >= 1
    primary_id = slot["candidate"]["id"]

    # 4. Swap with backup
    r_swap = client.post(f"/api/v1/candidates/{primary_id}/swap")
    assert r_swap.status_code == 200
    swapped = r_swap.json()
    active_cand_id = swapped["candidate"]["id"]
    assert active_cand_id != primary_id

    # 5. Manual edit & save verbatim — MUST NOT be rewritten by AI
    exact_human_text = "honestly spent $8.50 on an iced oat latte in brooklyn and stared at my ceiling for 20 minutes"
    r_save = client.patch(
        f"/api/v1/candidates/{active_cand_id}/draft",
        json={"body": exact_human_text, "edit_note": "人工精修测试"},
    )
    assert r_save.status_code == 200
    saved = r_save.json()
    assert saved["candidate"]["body"] == exact_human_text
    assert saved["candidate"]["human_edited"] is True

    # 6. Confirm -> SCHEDULED
    r_confirm = client.post(f"/api/v1/candidates/{active_cand_id}/confirm", json={})
    assert r_confirm.status_code == 200
    assert r_confirm.json()["status"] == "SCHEDULED"

    # 7. Execute publish (dry-run) -> PUBLISHED
    task_id = r_confirm.json()["task_id"]
    r_pub = client.post(f"/api/v1/publish/tasks/{task_id}/execute")
    assert r_pub.status_code == 200
    assert r_pub.json()["status"] == "PUBLISHED"

    # 8. Generate a second slot and discard it cleanly
    r_gen2 = client.post("/api/v1/autopilot/run", json={"account_id": acc.id, "custom_topic": "Rainy desk reset"})
    assert r_gen2.status_code == 201
    cand2_id = r_gen2.json()["candidate"]["id"]

    r_discard = client.post(
        f"/api/v1/candidates/{cand2_id}/discard",
        json={"reason": "今天不想发这条", "replace_slot": False},
    )
    assert r_discard.status_code == 200
    assert r_discard.json()["discarded"] is True

    db_session.expire_all()
    cand2 = db_session.get(Candidate, cand2_id)
    assert cand2 is not None and cand2.review_status == "DISCARDED"


def test_autopilot_tick_respects_review_required_vs_auto_unless_vetoed_and_hot_topic_guard(
    db_session: Session,
) -> None:
    now = datetime.now(timezone.utc)
    acc_rev, p_rev, _ = _seed_account_and_persona(db_session, suffix="rev")
    acc_auto, p_auto, _ = _seed_account_and_persona(db_session, suffix="auto")
    acc_auto.autopilot_mode = "auto_unless_vetoed"
    acc_auto.autopilot_config = {
        **(acc_auto.autopilot_config or {}),
        "hot_topic_requires_approval": True,
        "auto_publish_max_risk": "low",
    }
    db_session.commit()

    c1 = Candidate(
        persona_id=p_rev.id,
        account_id=acc_rev.id,
        genre="short-story",
        post_type="日常贴",
        body="small coffee break before finishing these sketches",
        lane="daily_life",
        origin="autopilot",
        topic_source="life_pillar",
        risk_level="low",
        review_status="PENDING_REVIEW",
    )
    c2 = Candidate(
        persona_id=p_auto.id,
        account_id=acc_auto.id,
        genre="short-story",
        post_type="日常贴",
        body="miso knocked my stylus off the desk for the third time today",
        lane="daily_life",
        origin="autopilot",
        topic_source="life_pillar",
        risk_level="low",
        review_status="PENDING_REVIEW",
    )
    c3 = Candidate(
        persona_id=p_auto.id,
        account_id=acc_auto.id,
        genre="short-story",
        post_type="日常贴",
        body="everyone arguing about $9 iced matcha today and honestly same",
        lane="daily_life",
        origin="autopilot",
        topic_source="hot_topic",
        risk_level="low",
        review_status="PENDING_REVIEW",
    )
    db_session.add_all([c1, c2, c3])
    db_session.flush()

    t1 = PublishTask(
        account_id=acc_rev.id,
        candidate_id=c1.id,
        status="AWAITING_APPROVAL",
        approval_state="PENDING",
        scheduled_at=now + timedelta(minutes=20),
        approval_deadline_at=now - timedelta(minutes=5),
    )
    t2 = PublishTask(
        account_id=acc_auto.id,
        candidate_id=c2.id,
        status="AWAITING_APPROVAL",
        approval_state="PENDING",
        scheduled_at=now + timedelta(minutes=25),
        approval_deadline_at=now - timedelta(minutes=5),
    )
    t3 = PublishTask(
        account_id=acc_auto.id,
        candidate_id=c3.id,
        status="AWAITING_APPROVAL",
        approval_state="PENDING",
        scheduled_at=now + timedelta(minutes=30),
        approval_deadline_at=now - timedelta(minutes=5),
    )
    db_session.add_all([t1, t2, t3])
    db_session.commit()

    stats = run_autopilot_tick(db_session, now=now)
    db_session.expire_all()
    assert db_session.get(PublishTask, t1.id).status == "SKIPPED"
    assert db_session.get(PublishTask, t2.id).status == "SCHEDULED"
    assert db_session.get(PublishTask, t2.id).approval_state == "AUTO_APPROVED"
    assert db_session.get(PublishTask, t3.id).status == "SKIPPED"
    assert stats["auto_approved"] >= 1
    assert stats["skipped_timeout"] >= 2


def test_persona_facts_and_manual_hot_topics_are_tenant_isolated(db_session: Session) -> None:
    with tenant_context(db_session, tenant_id="tenant-alpha", workspace_id="ws-alpha"):
        _, p_a, _ = _seed_account_and_persona(db_session, suffix="alpha")
        db_session.add(
            HotTopic(
                tenant_id="tenant-alpha",
                workspace_id="ws-alpha",
                market="US",
                source="manual",
                title="Alpha secret campaign trend",
                summary="Only alpha sees this",
                category="lifestyle",
                safety_level="safe",
                status="approved",
            )
        )
        db_session.commit()

    with tenant_context(db_session, tenant_id="tenant-beta", workspace_id="ws-beta"):
        facts_b = list(db_session.scalars(select(PersonaFact).where(PersonaFact.persona_id == p_a.id)).all())
        assert facts_b == []
        topics_b = list(db_session.scalars(select(HotTopic)).all())
        assert all(t.title != "Alpha secret campaign trend" for t in topics_b)


def test_hot_topic_sources_config_and_ssrf_guard(client: TestClient) -> None:
    # Default config returns built-in sources
    r_get = client.get("/api/v1/hot-topics/sources")
    assert r_get.status_code == 200
    body = r_get.json()
    assert body["google_trends_enabled"] is True
    assert len(body["builtin_sources"]) == 3

    # SSRF private/localhost URLs are rejected with 422
    for bad_url in ("http://127.0.0.1:8001/rss", "http://192.168.1.10/feed.xml", "http://localhost/feed"):
        r_bad = client.put(
            "/api/v1/hot-topics/sources",
            json={
                "google_trends_enabled": True,
                "wikimedia_enabled": True,
                "demo_fallback_enabled": True,
                "custom_rss_feeds": [{"name": "Bad", "url": bad_url, "market": "ALL", "enabled": True}],
            },
        )
        assert r_bad.status_code == 422

    # Valid public RSS feed persists cleanly
    r_put = client.put(
        "/api/v1/hot-topics/sources",
        json={
            "google_trends_enabled": True,
            "wikimedia_enabled": False,
            "demo_fallback_enabled": True,
            "custom_rss_feeds": [
                {"name": "Reddit Coffee", "url": "https://www.reddit.com/r/Coffee/.rss", "market": "US", "enabled": True}
            ],
        },
    )
    assert r_put.status_code == 200
    saved = r_put.json()
    assert saved["wikimedia_enabled"] is False
    assert len(saved["custom_rss_feeds"]) == 1
    assert saved["custom_rss_feeds"][0]["name"] == "Reddit Coffee"


def test_hot_topic_image_ocr_endpoint(client: TestClient) -> None:
    import base64
    import io
    from PIL import Image, ImageDraw, ImageFont

    # Invalid base64 rejected cleanly
    r_bad = client.post("/api/v1/hot-topics/ocr", json={"image_base64": "not-valid-base64!!!"})
    assert r_bad.status_code == 422

    # Valid screenshot with readable English + Chinese text
    img = Image.new("RGB", (760, 200), "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 36)
    except Exception:
        font = ImageFont.load_default()
    draw.text((24, 30), "Weekend Coffee Walk Trend", fill="black", font=font)
    draw.text((24, 100), "周末咖啡漫步成为新流行", fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    data_url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

    r_ok = client.post("/api/v1/hot-topics/ocr", json={"image_base64": data_url, "filename": "trend.png"})
    assert r_ok.status_code == 200
    data = r_ok.json()
    assert data["engine"]
    assert "coffee" in data["raw_text"].lower() or "周末" in data["raw_text"]
    assert data["suggested_title"]
    assert data["safety_level"] in {"safe", "caution", "blocked"}

