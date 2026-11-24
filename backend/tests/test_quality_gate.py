from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account import Persona
from app.models.brand import Brand
from app.schemas.generation import GeneratedDraft, GenerationPlanRequest, ReferenceAttribution
from app.services.assembly import build_generation_plan
from app.services.llm_provider import RuleBasedMockLLMProvider
from app.services.quality_gate import run_quality_gate_pipeline
from app.services.seed_loader import load_brand_from_json, load_persona_from_json, load_seed_cases


def _setup_context(db: Session):
    brand = load_brand_from_json(db)
    persona = load_persona_from_json(db)
    load_seed_cases(db)
    plan = build_generation_plan(
        db,
        GenerationPlanRequest(genre="short-story", topic="work trip", want_pr=True, fit_point="muay thai", seed=42),
    )
    provider = RuleBasedMockLLMProvider()
    return brand, persona, plan, provider


def _valid_draft(plan) -> GeneratedDraft:
    return GeneratedDraft(
        body=(
            "told a guy i fly out sunday for three weeks.\n\n"
            "we matched on duet over muay thai, and he immediately booked a class thursday at 7.\n\n"
            "what's your favorite green flag?"
        ),
        embed_carrier="文字",
        fit_point="muay thai",
        references=[
            ReferenceAttribution(
                element_id=e.element_id,
                case_id=e.case_id,
                role=e.role,
                slot=e.slot,
                borrow_and_modify="borrowed structure",
            )
            for e in plan.elements
        ],
        comment_angles=["angle 1", "angle 2", "angle 3"],
    )


def test_l1_blocks_over_500_chars(db_session: Session) -> None:
    brand, persona, plan, provider = _setup_context(db_session)
    draft = _valid_draft(plan).model_copy(update={"body": "a" * 505})
    _, report = run_quality_gate_pipeline(db_session, draft, plan, brand, persona, provider)
    assert report.passed is False
    assert report.blocked_layer == "L1"


def test_l2_qg2_5gram_copy_detection(db_session: Session) -> None:
    brand, persona, plan, provider = _setup_context(db_session)
    # Copy 5+ consecutive words from TH-DATING-005 or TH-DATING-068
    copied_phrase = (
        "told a guy on hinge i was leaving town friday for two weeks"
        if plan.skeleton_case_id == "TH-DATING-005"
        else "a guy i had been seeing for a month called us peers"
    )
    draft = _valid_draft(plan).model_copy(update={"body": f"{copied_phrase}. we talked about muay thai."})
    _, report = run_quality_gate_pipeline(db_session, draft, plan, brand, persona, provider)
    assert report.passed is False
    assert report.blocked_layer == "L2"
    assert any(c.rule_id == "QG-2" and not c.passed for c in report.checks)


def test_l2_qg3_competitor_and_first_sentence_brand_and_update_prefix(db_session: Session) -> None:
    brand, persona, plan, provider = _setup_context(db_session)

    # Competitor word (Hinge)
    draft_comp = _valid_draft(plan).model_copy(
        update={"body": "met him on Hinge after talking about muay thai.\n\nwhat do you think?"}
    )
    _, rep1 = run_quality_gate_pipeline(db_session, draft_comp, plan, brand, persona, provider)
    assert rep1.passed is False
    assert any(c.rule_id == "QG-3" and not c.passed for c in rep1.checks)

    # Brand in first sentence (GEN-7)
    draft_first = _valid_draft(plan).model_copy(
        update={"body": "duet matched us over muay thai.\n\nhe booked dinner right away."}
    )
    _, rep2 = run_quality_gate_pipeline(db_session, draft_first, plan, brand, persona, provider)
    assert rep2.passed is False
    assert any(c.rule_id == "QG-3" and not c.passed for c in rep2.checks)

    # Update prefix without prior context
    draft_upd = _valid_draft(plan).model_copy(
        update={"body": "Update: told a guy i leave sunday.\n\nmatched on duet over muay thai."}
    )
    _, rep3 = run_quality_gate_pipeline(db_session, draft_upd, plan, brand, persona, provider)
    assert rep3.passed is False
    assert any(c.rule_id == "QG-3" and not c.passed for c in rep3.checks)


def test_l2_qg4_missing_fit_point_and_qg6_extrapolation(db_session: Session) -> None:
    brand, persona, plan, provider = _setup_context(db_session)

    # QG-4: fit_point "muay thai" missing from body
    draft_no_fp = _valid_draft(plan).model_copy(
        update={"body": "told a guy i leave sunday.\n\nwe met on duet and grabbed tacos."}
    )
    _, rep_fp = run_quality_gate_pipeline(db_session, draft_no_fp, plan, brand, persona, provider)
    assert rep_fp.passed is False
    assert any(c.rule_id == "QG-4" and not c.passed for c in rep_fp.checks)

    # QG-6: evidence extrapolation
    draft_extrap = _valid_draft(plan).model_copy(
        update={"body": "told a guy i leave sunday.\n\neveryone in the comments says duet + muay thai works."}
    )
    _, rep_ex = run_quality_gate_pipeline(db_session, draft_extrap, plan, brand, persona, provider)
    assert rep_ex.passed is False
    assert any(c.rule_id == "QG-6" and not c.passed for c in rep_ex.checks)


def test_l3_ai_flavor_triggers_rewrite_and_passes(db_session: Session) -> None:
    brand, persona, plan, provider = _setup_context(db_session)
    ai_draft = _valid_draft(plan).model_copy(
        update={
            "body": (
                "in a world where dating feels like a game-changer landscape.\n\n"
                "we matched on duet over muay thai and decided to delve into real conversation.\n\n"
                "what's your green flag?"
            )
        }
    )
    final_draft, report = run_quality_gate_pipeline(db_session, ai_draft, plan, brand, persona, provider)
    assert report.passed is True
    assert report.rewrite_attempts >= 1
    assert report.ai_flavor_score <= 0.4
    assert "muay thai" in final_draft.body.lower()


def test_l4_qg5_strips_ungrounded_comment_entry(db_session: Session) -> None:
    brand, persona, plan, provider = _setup_context(db_session)
    # Remove any question/comment hook from body so the 评论入口 element has no grounding
    draft = _valid_draft(plan).model_copy(
        update={
            "body": (
                "told a guy i fly out sunday for three weeks.\n\n"
                "we matched on duet over muay thai and he booked a class thursday at 7.\n\n"
                "tacos turned into midnight."
            )
        }
    )
    final_draft, report = run_quality_gate_pipeline(db_session, draft, plan, brand, persona, provider)
    assert report.passed is True
    assert len(report.removed_ungrounded_elements) >= 1
    assert any("QG-5" in w for w in report.warnings)
    assert all(r.element_id not in report.removed_ungrounded_elements for r in final_draft.references)
