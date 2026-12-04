from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.schemas.generation import GeneratedDraft, GenerationPlanRequest, ReferenceAttribution
from app.services.assembly import build_generation_plan
from app.services.llm_provider import RuleBasedMockLLMProvider
from app.services.quality_gate import run_quality_gate_pipeline
from app.services.seed_loader import load_brand_from_json, load_persona_from_json, load_seed_cases


def test_qg7_persona_avoid_topics_and_casing_rules(db_session: Session) -> None:
    brand = load_brand_from_json(db_session)
    persona = load_persona_from_json(db_session)
    load_seed_cases(db_session)

    # Add a custom literal must_avoid keyword alongside built-in categories
    persona.must_avoid_topics = [*list(persona.must_avoid_topics or []), "星座"]
    db_session.commit()

    plan = build_generation_plan(
        db_session,
        GenerationPlanRequest(genre="short-story", topic="weekend walk", want_pr=False, seed=12),
    )
    provider = RuleBasedMockLLMProvider()

    base_refs = [
        ReferenceAttribution(
            element_id=e.element_id,
            case_id=e.case_id,
            role=e.role,
            slot=e.slot,
            borrow_and_modify="borrowed structure",
        )
        for e in plan.elements
    ]

    # 1. Built-in category tag ('explicit_sexual_topics' -> 'one night stand') blocked by QG-7
    draft_cat = GeneratedDraft(
        body="told him i was not looking for a one night stand before my trip.",
        embed_carrier="无",
        references=base_refs,
        comment_angles=["a1", "a2", "a3"],
    )
    _, rep_cat = run_quality_gate_pipeline(db_session, draft_cat, plan, brand, persona, provider)
    assert rep_cat.passed is False
    assert rep_cat.blocked_layer == "L2"
    assert any(c.rule_id == "QG-7" and not c.passed for c in rep_cat.checks)

    # 2. Custom literal avoid word ('星座') blocked by QG-7
    draft_custom = GeneratedDraft(
        body="我们聊了半天星座，结果发现完全不合拍。",
        embed_carrier="无",
        references=base_refs,
        comment_angles=["a1", "a2", "a3"],
    )
    _, rep_custom = run_quality_gate_pipeline(db_session, draft_custom, plan, brand, persona, provider)
    assert rep_custom.passed is False
    assert any(c.rule_id == "QG-7" and not c.passed for c in rep_custom.checks)

    # 3. Uppercase letters violate Maya's casing='all_lowercase'
    draft_upper = GeneratedDraft(
        body="Told a guy I fly out Sunday for two weeks.",
        embed_carrier="无",
        references=base_refs,
        comment_angles=["a1", "a2", "a3"],
    )
    _, rep_upper = run_quality_gate_pipeline(db_session, draft_upper, plan, brand, persona, provider)
    assert rep_upper.passed is False
    assert any(c.rule_id == "QG-7" and not c.passed for c in rep_upper.checks)


def test_review_deck_persona_card_and_account_mismatch_guard(client: TestClient, db_session: Session) -> None:
    load_brand_from_json(db_session)
    load_persona_from_json(db_session)
    load_seed_cases(db_session)

    # Create a second account not bound to Maya
    other_acc = client.post(
        "/api/v1/accounts",
        json={
            "handle": "@second_matrix_acc",
            "display_name": "Second Account",
            "oauth_access_token": "THAA_SECOND_ACCOUNT_TOKEN_12345",
            "verify_before_save": False,
        },
    ).json()

    plan = client.post(
        "/api/v1/generations/plan",
        json={"genre": "short-story", "topic": "coffee walk", "want_pr": False, "seed": 21},
    ).json()
    cand_id = client.post(
        "/api/v1/generations/execute",
        json={"plan": plan, "render_asset": False, "persist": True},
    ).json()["candidate"]["id"]

    # Review deck right column must expose persona context & bound account
    deck = client.get(f"/api/v1/candidates/{cand_id}/review-deck").json()
    p_view = deck["right_column"]["persona"]
    assert p_view is not None
    assert p_view["persona_key"] == "persona-ny-maya-01"
    assert p_view["bound_account_id"] == "threads_oauth_acc_8821"

    # Approving with mismatched account_id without confirmation must be blocked (422)
    mismatch_resp = client.post(
        f"/api/v1/candidates/{cand_id}/approve",
        json={
            "product_check_confirmed": True,
            "schedule_publish": True,
            "account_id": other_acc["id"],
            "allow_account_mismatch": False,
        },
    )
    assert mismatch_resp.status_code == 422
    assert "人设与发布账号不一致" in mismatch_resp.json()["detail"]

    # Approving with explicit allow_account_mismatch=True succeeds
    override_resp = client.post(
        f"/api/v1/candidates/{cand_id}/approve",
        json={
            "product_check_confirmed": True,
            "schedule_publish": True,
            "account_id": other_acc["id"],
            "allow_account_mismatch": True,
        },
    )
    assert override_resp.status_code == 200
    assert override_resp.json()["publish_task"]["account_id"] == other_acc["id"]
