from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account import Persona
from app.models.brand import Brand
from app.models.candidate import Candidate
from app.schemas.generation import (
    CandidateOut,
    GenerationExecuteRequest,
    GenerationExecuteResponse,
)
from app.services.asset_renderer import AssetRenderer
from app.services.llm_provider import LLMProvider, get_llm_provider
from app.services.quality_gate import run_quality_gate_pipeline


def execute_generation_plan(
    db: Session,
    req: GenerationExecuteRequest,
    *,
    llm_provider: LLMProvider | None = None,
    asset_renderer: AssetRenderer | None = None,
) -> GenerationExecuteResponse:
    """Execute GenerationPlan -> LLM -> AssetRenderer -> L1-L4 Quality Gate -> Persist Candidate."""

    plan = req.plan
    brand = db.get(Brand, plan.brand_id)
    if brand is None:
        raise ValueError(f"Brand '{plan.brand_id}' 不存在")

    persona = db.scalar(select(Persona).where(Persona.persona_key == plan.persona_key))
    if persona is None:
        raise ValueError(f"Persona '{plan.persona_key}' 不存在")

    provider = llm_provider or get_llm_provider()
    draft = provider.generate_draft(plan, brand, persona)

    final_draft, gate_report = run_quality_gate_pipeline(db, draft, plan, brand, persona, provider)

    rendered_asset_url: str | None = None
    if gate_report.passed and req.render_asset and plan.genre in {"chat-log", "profile-card"} and final_draft.asset_payload:
        renderer = asset_renderer or AssetRenderer()
        rendered_asset_url = renderer.render(plan.genre, final_draft.asset_payload)  # type: ignore[arg-type]

    candidate_out: CandidateOut | None = None
    if req.persist:
        cand = Candidate(
            account_id=plan.account_id,
            persona_id=plan.persona_id,
            genre=plan.genre,
            post_type=plan.post_type,
            body=final_draft.body,
            asset_payload=final_draft.asset_payload,
            rendered_asset_url=rendered_asset_url,
            embed_carrier=final_draft.embed_carrier,
            fit_point=final_draft.fit_point,
            references_data=[r.model_dump() for r in final_draft.references],
            inherited_constraints=plan.inherited_constraints,
            is_concept=final_draft.is_concept,
            needs_product_check=final_draft.needs_product_check,
            downgrade_reason=final_draft.downgrade_reason,
            comment_angles=final_draft.comment_angles,
            ai_flavor_score=gate_report.ai_flavor_score,
            gate_report=gate_report.model_dump(),
            review_status="PENDING_REVIEW" if gate_report.passed else "GATE_BLOCKED",
        )
        db.add(cand)
        db.commit()
        db.refresh(cand)
        candidate_out = CandidateOut.model_validate(cand)

    return GenerationExecuteResponse(
        candidate=candidate_out,
        draft=final_draft,
        gate_report=gate_report,
        rendered_asset_url=rendered_asset_url,
    )
