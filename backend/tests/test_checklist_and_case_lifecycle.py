from __future__ import annotations

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.account import Account, Persona
from app.models.brand import Brand
from app.models.candidate import Candidate
from app.models.case import ReferenceCase
from app.schemas.generation import GeneratedDraft, GenerationPlanRequest
from app.services.assembly import build_generation_plan
from app.services.llm_provider import RuleBasedMockLLMProvider
from app.services.memory import record_post_memory
from app.services.quality_gate import run_quality_gate_pipeline
from app.services.seed_loader import load_brand_from_json, load_persona_from_json, load_seed_cases


def _seed(db):
    load_brand_from_json(db)
    load_persona_from_json(db)
    load_seed_cases(db)


def test_case_usage_cap_retirement_summary_and_archive_restore(client, db_session, monkeypatch):
    """Item 1: Cases hitting MAX_CASE_USAGE_COUNT are excluded from assembly, listed in maintenance summary, and archivable."""
    _seed(db_session)
    monkeypatch.setattr(settings, "max_case_usage_count", 3)

    # Mark all short-story skeleton cases except TH-DATING-005 as exhausted (usage_count >= 3)
    cases = list(db_session.scalars(select(ReferenceCase)).all())
    for c in cases:
        if c.case_id != "TH-DATING-005":
            c.usage_count = 3
        else:
            c.usage_count = 0
    db_session.commit()

    # Assembly must ONLY pick TH-DATING-005 (and must NOT borrow aux/comment from exhausted cases)
    plan = build_generation_plan(
        db_session,
        GenerationPlanRequest(genre="short-story", topic="coffee", want_pr=False, seed=1),
    )
    assert plan.skeleton_case_id == "TH-DATING-005"
    assert all(e.case_id == "TH-DATING-005" for e in plan.elements)

    # Now exhaust TH-DATING-005 too -> assembly must raise clear ValueError
    c5 = db_session.get(ReferenceCase, "TH-DATING-005")
    assert c5 is not None
    c5.usage_count = 3
    db_session.commit()
    with pytest.raises(ValueError, match="最大使用次数上限"):
        build_generation_plan(
            db_session,
            GenerationPlanRequest(genre="short-story", topic="coffee", want_pr=False, seed=1),
        )

    # Maintenance summary must list exhausted cases as retirement candidates
    maint = client.get("/api/v1/cases/maintenance/summary")
    assert maint.status_code == 200
    mdata = maint.json()
    assert mdata["retirement_candidates_count"] >= 1
    assert any(rc["case_id"] == "TH-DATING-005" for rc in mdata["retirement_candidates"])

    # Archive TH-DATING-005 -> status becomes ARCHIVED, audit recorded
    arch = client.post(
        "/api/v1/cases/TH-DATING-005/archive",
        json={"reason": "已用满上限，淘汰归档", "operator": "qa"},
    )
    assert arch.status_code == 200
    assert arch.json()["status"] == "ARCHIVED"

    # Restore TH-DATING-005 -> status becomes ADMITTED again
    rest = client.post("/api/v1/cases/TH-DATING-005/restore")
    assert rest.status_code == 200
    assert rest.json()["status"] == "ADMITTED"


def test_gate_blocked_cannot_be_approved_sentence_case_and_semantic_mem4(client, db_session):
    """Items 2, 3, 4: GATE_BLOCKED blocked from approve, sentence_case QG-7 enforced, semantic MEM-4 blocks subtle conflict."""
    _seed(db_session)
    acct = db_session.scalar(select(Account))
    persona = db_session.scalar(select(Persona))
    brand = db_session.scalar(select(Brand))
    assert acct is not None and persona is not None and brand is not None

    # 1. GATE_BLOCKED candidate cannot be approved via API, but appears when include_blocked=true
    blocked_cand = Candidate(
        account_id=acct.id,
        persona_id=persona.id,
        genre="short-story",
        post_type="日常贴",
        body="blocked draft",
        review_status="GATE_BLOCKED",
        gate_report={"passed": False, "checks": [{"rule_id": "MEM-4", "layer": "L2", "passed": False, "message": "conflict"}]},
    )
    db_session.add(blocked_cand)
    db_session.commit()

    # Default pending excludes GATE_BLOCKED; include_blocked=true includes it
    p1 = client.get("/api/v1/candidates/pending")
    assert all(c["id"] != blocked_cand.id for c in p1.json())
    p2 = client.get("/api/v1/candidates/pending?include_blocked=true")
    assert any(c["id"] == blocked_cand.id for c in p2.json())

    # Review deck exposes gate_passed=False and memory_conflicts
    deck = client.get(f"/api/v1/candidates/{blocked_cand.id}/review-deck").json()
    assert deck["right_column"]["gate_passed"] is False
    assert len(deck["right_column"]["memory_conflicts"]) == 1

    # Approving GATE_BLOCKED must fail with 422
    app_r = client.post(
        f"/api/v1/candidates/{blocked_cand.id}/approve",
        json={"product_check_confirmed": True, "schedule_publish": False},
    )
    assert app_r.status_code == 422
    assert "GATE_BLOCKED" in app_r.json()["detail"]

    # 2. sentence_case QG-7 catches lowercase start and standalone lowercase 'i'
    persona.writing_style = {"casing": "sentence_case"}
    db_session.commit()

    plan = build_generation_plan(
        db_session,
        GenerationPlanRequest(genre="short-story", topic="coffee", want_pr=False, seed=7),
    )
    bad_case_draft = GeneratedDraft(
        body="went out for coffee and i forgot my wallet at home.",
        embed_carrier="无",
        references=[],
        comment_angles=["a", "b", "c"],
    )
    _, rep_case = run_quality_gate_pipeline(
        db_session, bad_case_draft, plan, brand, persona, RuleBasedMockLLMProvider()
    )
    assert rep_case.passed is False
    qg7 = next(c for c in rep_case.checks if c.rule_id == "QG-7")
    assert "sentence_case" in qg7.message

    # 3. Semantic MEM-4 catches subtle contradiction (allergic to seafood vs ate oysters)
    record_post_memory(
        db_session,
        account_id=acct.id,
        body="I am severely allergic to all seafood so sushi dates are off the table.",
    )

    class _SemanticSpyProvider(RuleBasedMockLLMProvider):
        def check_semantic_contradictions(self, draft_body, memories):
            if "oysters" in draft_body.lower():
                return [
                    {
                        "memory_id": memories[0]["memory_id"],
                        "previous_fact": "severely allergic to all seafood",
                        "draft_fact": "ate a dozen oysters",
                        "source_excerpt": memories[0]["body"],
                    }
                ]
            return []

    oyster_draft = GeneratedDraft(
        body="We went to a cozy bar downtown and ate a dozen oysters before walking home.",
        embed_carrier="无",
        references=[],
        comment_angles=["a", "b", "c"],
    )
    _, rep_sem = run_quality_gate_pipeline(
        db_session, oyster_draft, plan, brand, persona, _SemanticSpyProvider()
    )
    assert rep_sem.passed is False
    assert rep_sem.blocked_layer == "L2"
    assert any(c.rule_id == "MEM-4-SEMANTIC" and not c.passed for c in rep_sem.checks)
    # Even when blocked at L2, AI flavor breakdown & 11-item self-audit are populated for single-pass review editing
    assert len(rep_sem.ai_flavor_breakdown) == 11
    assert len(rep_sem.self_audit_11) == 11
