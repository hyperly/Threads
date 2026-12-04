from app.models.account import Persona
from app.models.brand import Brand
from app.models.market import MarketPack
from app.schemas.generation import GeneratedDraft, GenerationPlanRequest
from app.services.assembly import build_generation_plan
from app.services.engage import detect_comment_skepticism
from app.services.llm_provider import RuleBasedMockLLMProvider
from app.services.quality_gate import run_quality_gate_pipeline
from app.services.seed_loader import load_brand_from_json, load_persona_from_json, load_seed_cases


def test_market_pack_crud_binding_guard_and_runtime_enforcement(client, db_session):
    load_brand_from_json(db_session)
    load_persona_from_json(db_session)
    load_seed_cases(db_session)

    # 1. Create a new independent Market Pack (UK)
    uk_payload = {
        "market_id": "UK",
        "name": "英国市场 (UK)",
        "language": "en-GB",
        "timezones": ["Europe/London"],
        "compliance_notes": "ASA UK dating ad compliance",
        "ai_high_freq_words": ["delve", "bespoke"],
        "ai_template_phrases": ["plot twist:"],
        "skepticism_keywords": ["sponsored_promo", "paid_shill"],
        "safety_exclusions": ["politics", "cryptocurrency"],
        "case_search_directions": ["london dating", "flatshare"],
    }
    r_put = client.put("/api/v1/markets/UK", json=uk_payload)
    assert r_put.status_code == 200, r_put.text
    assert r_put.json()["market_id"] == "UK"

    r_get = client.get("/api/v1/markets/UK")
    assert r_get.status_code == 200
    assert r_get.json()["language"] == "en-GB"

    # 2. Deleting US market pack must fail (409) because duet-us is bound to US
    r_del_us = client.delete("/api/v1/markets/US")
    assert r_del_us.status_code == 409

    # 3. ENGAGE-1 skepticism detection respects MarketPack.skepticism_keywords
    uk_mp = db_session.get(MarketPack, "UK")
    assert detect_comment_skepticism("totally a sponsored_promo post", uk_mp) is True
    assert detect_comment_skepticism("totally a sponsored_promo post", None) is False

    # 4. L2 QG-3 blocks drafts matching MarketPack.safety_exclusions
    us_mp = db_session.get(MarketPack, "US")
    us_mp.safety_exclusions = list(us_mp.safety_exclusions or []) + ["cryptocurrency"]
    db_session.commit()

    brand = db_session.get(Brand, "duet-us")
    persona = db_session.query(Persona).filter(Persona.persona_key == "persona-ny-maya-01").first()
    plan = build_generation_plan(
        db_session,
        GenerationPlanRequest(
            brand_id="duet-us",
            persona_key="persona-ny-maya-01",
            genre="short-story",
            topic="first date at a brooklyn bookstore",
            want_pr=False,
            seed=42,
        ),
    )
    provider = RuleBasedMockLLMProvider()
    draft = provider.generate_draft(plan, brand, persona)
    bad_draft = GeneratedDraft(**{**draft.model_dump(), "body": draft.body + " he kept pitching cryptocurrency all night."})
    _, report = run_quality_gate_pipeline(db_session, bad_draft, plan, brand, persona, provider)
    assert report.passed is False
    assert report.blocked_layer == "L2"
    qg3 = next(c for c in report.checks if c.rule_id == "QG-3")
    assert qg3.passed is False
    assert "安全排除项" in qg3.message

    # 5. Unbound UK market pack can be cleanly deleted
    r_del_uk = client.delete("/api/v1/markets/UK")
    assert r_del_uk.status_code == 200
    assert r_del_uk.json()["deleted"] is True
