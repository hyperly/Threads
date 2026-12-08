from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account import Persona
from app.models.brand import Brand
from app.models.candidate import Candidate
from app.models.case import InsertionLanguageSample
from app.schemas.generation import (
    CandidateOut,
    GenerationExecuteRequest,
    GenerationExecuteResponse,
    GenerationPlanRequest,
    GenerationVariantsRequest,
)
from app.services.assembly import build_generation_plan
from app.services.asset_renderer import AssetRenderer
from app.services.llm_gateway import MeteredLLMGateway
from app.services.llm_provider import LLMProvider
from app.services.quality_gate import run_quality_gate_pipeline


def execute_generation_plan(
    db: Session,
    req: GenerationExecuteRequest,
    *,
    llm_provider: LLMProvider | None = None,
    asset_renderer: AssetRenderer | None = None,
    created_by_user_id: str | None = None,
) -> GenerationExecuteResponse:
    """Execute GenerationPlan -> LLM -> AssetRenderer -> L1-L4 Quality Gate -> Persist Candidate."""

    plan = req.plan
    brand = db.get(Brand, plan.brand_id)
    if brand is None:
        raise ValueError(f"Brand '{plan.brand_id}' 不存在")

    persona = db.scalar(select(Persona).where(Persona.persona_key == plan.persona_key))
    if persona is None:
        raise ValueError(f"Persona '{plan.persona_key}' 不存在")

    gateway = MeteredLLMGateway(db, base_provider=llm_provider)
    draft = gateway.generate_draft(plan, brand, persona)

    final_draft, gate_report = run_quality_gate_pipeline(db, draft, plan, brand, persona, gateway)

    rendered_asset_url: str | None = None
    if gate_report.passed and req.render_asset and plan.genre in {"chat-log", "profile-card"} and final_draft.asset_payload:
        renderer = asset_renderer or AssetRenderer(tenant_id=db.info.get("tenant_id"))
        rendered_asset_url = renderer.render(plan.genre, final_draft.asset_payload, tenant_id=db.info.get("tenant_id"))  # type: ignore[arg-type]

    candidate_out: CandidateOut | None = None
    if req.persist:
        cand = Candidate(
            created_by_user_id=created_by_user_id,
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
            brand_version=brand.version,
            prompt_template_version=gateway.last_template_version,
            version_history=[],
            brand_substitution_check=gate_report.brand_substitution_check,
            review_status="PENDING_REVIEW" if gate_report.passed else "GATE_BLOCKED",
        )
        db.add(cand)
        # Issue #8: Increment InsertionLanguageSample.use_count & last_used_at for true rotation
        if gate_report.passed and plan.insertion_sample and plan.insertion_sample.get("sample_id"):
            il_obj = db.get(InsertionLanguageSample, plan.insertion_sample["sample_id"])
            if il_obj is not None:
                il_obj.use_count += 1
                il_obj.last_used_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(cand)
        candidate_out = CandidateOut.model_validate(cand)

    return GenerationExecuteResponse(
        candidate=candidate_out,
        draft=final_draft,
        gate_report=gate_report,
        rendered_asset_url=rendered_asset_url,
    )


def generate_multiple_variants(
    db: Session,
    req: GenerationVariantsRequest,
    *,
    llm_provider: LLMProvider | None = None,
    asset_renderer: AssetRenderer | None = None,
    created_by_user_id: str | None = None,
) -> list[dict]:
    """PRD-v5.1 GEN-5: Generate 2-3 genuinely different candidate variants using distinct seeds/skeletons."""

    base_seed = req.seed if req.seed is not None else 100
    results: list[dict] = []
    for i in range(req.variant_count):
        plan_req = GenerationPlanRequest(
            brand_id=req.brand_id,
            persona_key=req.persona_key,
            genre=req.genre,
            topic=req.topic,
            want_pr=req.want_pr,
            fit_point=req.fit_point,
            weekly_total_posts=req.weekly_total_posts,
            has_prior_context=req.has_prior_context,
            seed=base_seed + i * 17,
        )
        plan = build_generation_plan(db, plan_req)
        exec_res = execute_generation_plan(
            db,
            GenerationExecuteRequest(plan=plan, render_asset=req.render_asset, persist=req.persist),
            llm_provider=llm_provider,
            asset_renderer=asset_renderer,
            created_by_user_id=created_by_user_id,
        )
        results.append(
            {
                "variant_index": i + 1,
                "plan": plan.model_dump(mode="json"),
                "result": exec_res.model_dump(mode="json"),
            }
        )
    return results
