from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account import Account, Persona
from app.models.candidate import Candidate
from app.models.case import CaseElement, ReferenceCase
from app.models.publish import PublishTask
from app.schemas.review import (
    ApproveCandidateRequest,
    ConstraintCheckView,
    RejectCandidateRequest,
    ReviewDeckOut,
    ReviewElementBreakdown,
    ReviewFlags,
    ReviewLeftColumn,
    ReviewMiddleColumn,
    ReviewPersonaView,
    ReviewReferenceCaseView,
    ReviewRightColumn,
)


def _compute_highlight_spans(archive_text: str) -> list[list[int]]:
    """Highlight the opening hook sentence and final sentence for quick visual comparison."""

    text = archive_text.strip()
    if not text:
        return []
    spans: list[list[int]] = []
    first_end = min(len(text), 80)
    for sep in (".", "!", "?", "\n"):
        idx = text.find(sep)
        if 10 <= idx < first_end:
            first_end = idx + 1
    spans.append([0, first_end])
    if len(text) > first_end + 20:
        spans.append([max(first_end + 1, len(text) - 70), len(text)])
    return spans


def build_review_deck(db: Session, candidate_id: str) -> ReviewDeckOut:
    """Aggregate three-column review deck data (Architecture §3.5, PRD-v3 §7)."""

    cand = db.get(Candidate, candidate_id)
    if cand is None:
        raise KeyError(f"Candidate '{candidate_id}' not found")

    refs = list(cand.references_data or [])
    element_ids = [r.get("element_id") for r in refs if r.get("element_id")]
    elements_by_id: dict[str, CaseElement] = {}
    if element_ids:
        rows = db.scalars(select(CaseElement).where(CaseElement.element_id.in_(element_ids))).all()
        elements_by_id = {e.element_id: e for e in rows}

    case_ids_ordered: list[str] = []
    for r in refs:
        cid = r.get("case_id")
        if not cid and r.get("element_id") in elements_by_id:
            cid = elements_by_id[r["element_id"]].case_id
        if cid and cid not in case_ids_ordered:
            case_ids_ordered.append(cid)

    cases_by_id: dict[str, ReferenceCase] = {}
    if case_ids_ordered:
        case_rows = db.scalars(select(ReferenceCase).where(ReferenceCase.case_id.in_(case_ids_ordered))).all()
        cases_by_id = {c.case_id: c for c in case_rows}

    left_cases: list[ReviewReferenceCaseView] = []
    evidence_levels: list[str] = []
    for cid in case_ids_ordered:
        c = cases_by_id.get(cid)
        if c is None:
            continue
        first_post = str((c.source or {}).get("first_post", ""))
        ev_level = str((c.source or {}).get("evidence_level", "仅首帖"))
        evidence_levels.append(ev_level)
        left_cases.append(
            ReviewReferenceCaseView(
                case_id=c.case_id,
                title_zh=c.title_zh,
                form=c.form,
                valence=c.valence,
                usage_scope=c.usage_scope,
                evidence_level=ev_level,
                archive_text=first_post,
                highlight_spans=_compute_highlight_spans(first_post),
            )
        )

    element_breakdown: list[ReviewElementBreakdown] = []
    for r in refs:
        eid = str(r.get("element_id", ""))
        elem_obj = elements_by_id.get(eid)
        element_breakdown.append(
            ReviewElementBreakdown(
                element_id=eid,
                case_id=r.get("case_id") or (elem_obj.case_id if elem_obj else None),
                role=str(r.get("role", elem_obj.role if elem_obj else "")),
                slot=str(r.get("slot", "")),
                borrowed_and_modified=str(r.get("borrow_and_modify", "")),
                grounded_span=r.get("grounded_span"),
                use_count=elem_obj.use_count if elem_obj else 0,
                reject_count=elem_obj.reject_count if elem_obj else 0,
                skeptic_count=elem_obj.skeptic_count if elem_obj else 0,
                skeptic_warning=(elem_obj.skeptic_count >= 2) if elem_obj else False,
                pending_constraint_suggestions=list(elem_obj.pending_constraint_suggestions or []) if elem_obj else [],
            )
        )

    gate_report = cand.gate_report or {}
    gate_passed = bool(gate_report.get("passed", True))
    constraints_check = [
        ConstraintCheckView(constraint=c, passed=gate_passed) for c in (cand.inherited_constraints or [])
    ]

    overall_evidence = "仅首帖" if ("仅首帖" in evidence_levels or not evidence_levels) else evidence_levels[0]

    persona_view: ReviewPersonaView | None = None
    if cand.persona_id:
        persona_obj = db.get(Persona, cand.persona_id)
        if persona_obj is not None:
            bound_acc = db.get(Account, persona_obj.account_id) if persona_obj.account_id else None
            persona_view = ReviewPersonaView(
                persona_id=persona_obj.id,
                persona_key=persona_obj.persona_key,
                name=persona_obj.name,
                backstory=persona_obj.backstory,
                personality_traits=list(persona_obj.personality_traits or []),
                writing_style=dict(persona_obj.writing_style or {}),
                must_avoid_topics=list(persona_obj.must_avoid_topics or []),
                publish_policy=dict(persona_obj.publish_policy or {}),
                bound_account_id=persona_obj.account_id,
                bound_account_handle=bound_acc.handle if bound_acc else None,
            )

    return ReviewDeckOut(
        candidate_id=cand.id,
        review_status=cand.review_status,
        left_column=ReviewLeftColumn(reference_cases=left_cases),
        middle_column=ReviewMiddleColumn(
            genre=cand.genre,
            post_type=cand.post_type,
            body=cand.body,
            char_count=len(cand.body),
            embed_carrier=cand.embed_carrier,
            fit_point=cand.fit_point,
            asset_payload=cand.asset_payload,
            rendered_asset_url=cand.rendered_asset_url,
            comment_angles=list(cand.comment_angles or []),
            ai_flavor_score=cand.ai_flavor_score,
        ),
        right_column=ReviewRightColumn(
            persona=persona_view,
            element_breakdown=element_breakdown,
            inherited_constraints_check=constraints_check,
            flags=ReviewFlags(
                is_concept=cand.is_concept,
                needs_product_check=cand.needs_product_check,
                product_check_confirmed=cand.product_check_confirmed,
                evidence_level=overall_evidence,
                downgrade_reason=cand.downgrade_reason,
            ),
            gate_warnings=list(gate_report.get("warnings", [])),
            gate_passed=bool(gate_report.get("passed", cand.review_status != "GATE_BLOCKED")),
            gate_checks=list(gate_report.get("checks", [])),
            self_audit_11=list(gate_report.get("self_audit_11", [])),
            memory_conflicts=[
                c
                for c in (gate_report.get("checks") or [])
                if str(c.get("rule_id", "")).startswith("MEM-4") and not c.get("passed", True)
            ],
            ai_flavor_score_100=int(gate_report.get("ai_flavor_score_100", round(cand.ai_flavor_score * 100))),
            ai_flavor_breakdown=list(gate_report.get("ai_flavor_breakdown", [])),
            brand_substitution_check=cand.brand_substitution_check or gate_report.get("brand_substitution_check"),
            brand_version=cand.brand_version,
            version_history=list(cand.version_history or []),
        ),
    )


def validate_persona_account_binding(
    db: Session,
    cand: Candidate,
    target_account_id: str | None,
    *,
    allow_mismatch: bool,
) -> None:
    """Block accidental cross-account publishing when Candidate's Persona is bound to another Account."""
    if not target_account_id or not cand.persona_id or allow_mismatch:
        return
    persona_obj = db.get(Persona, cand.persona_id)
    if persona_obj is None or not persona_obj.account_id:
        return
    if persona_obj.account_id != target_account_id:
        bound_acc = db.get(Account, persona_obj.account_id)
        target_acc = db.get(Account, target_account_id)
        bound_label = bound_acc.handle if bound_acc else persona_obj.account_id
        target_label = target_acc.handle if target_acc else target_account_id
        raise ValueError(
            f"人设与发布账号不一致：当前内容按人设「{persona_obj.name}」（绑定账号 {bound_label}）生成，"
            f"不能直接发布至 {target_label}。如确需跨账号发布，请勾选确认跨账号发布。"
        )


def approve_candidate(
    db: Session,
    candidate_id: str,
    req: ApproveCandidateRequest,
) -> tuple[Candidate, PublishTask | None]:
    """RV-3 & Persona-Account Guard: Approve candidate."""

    cand = db.get(Candidate, candidate_id)
    if cand is None:
        raise KeyError(f"Candidate '{candidate_id}' not found")

    if cand.review_status == "GATE_BLOCKED":
        raise ValueError("门禁未通过（GATE_BLOCKED），请先在审核台修改文案并重新通过全部检测后再批准")

    if cand.needs_product_check and not req.product_check_confirmed:
        raise ValueError("RV-3 阻断：该候选涉及未确认的产品功能，必须先勾选人工核对真实产品功能")

    chosen_account_id = req.account_id or cand.account_id
    if req.schedule_publish:
        validate_persona_account_binding(
            db, cand, chosen_account_id, allow_mismatch=req.allow_account_mismatch
        )

    cand.product_check_confirmed = req.product_check_confirmed or cand.product_check_confirmed
    cand.review_status = "APPROVED"

    task: PublishTask | None = None
    if req.schedule_publish:
        idem_key = f"pub-{cand.id}"
        existing_task = db.scalar(select(PublishTask).where(PublishTask.idempotency_key == idem_key))
        if existing_task is not None:
            task = existing_task
        else:
            persona_obj = db.get(Persona, cand.persona_id) if cand.persona_id else None
            base_time = req.scheduled_at or datetime.now(timezone.utc)
            jitter = 0
            if req.scheduled_at is not None:
                import random

                jitter = random.choice([-7, -5, -3, 3, 5, 7, 9, 11])
                base_time = base_time + timedelta(minutes=jitter)
            task = PublishTask(
                candidate_id=cand.id,
                account_id=chosen_account_id,
                idempotency_key=idem_key,
                scheduled_at=base_time,
                jitter_minutes=jitter,
                brand_version=cand.brand_version,
                persona_version=persona_obj.version if persona_obj else None,
                status="SCHEDULED",
            )
            db.add(task)

    db.commit()
    db.refresh(cand)
    if task is not None:
        db.refresh(task)
    return cand, task


def reject_candidate(
    db: Session,
    candidate_id: str,
    req: RejectCandidateRequest,
) -> tuple[Candidate, bool]:
    """RV-1 & RV-2: Structured rejection tied to an element or constraint; >=3 rejects triggers suggestion."""

    cand = db.get(Candidate, candidate_id)
    if cand is None:
        raise KeyError(f"Candidate '{candidate_id}' not found")

    if not req.target_element_id and not req.target_constraint:
        raise ValueError("RV-1 校验失败：打回原因必须指向一个具体元素 (target_element_id) 或一条约束 (target_constraint)")

    cand.review_status = "REJECTED"
    cand.rejection_reason = {
        "category": req.category,
        "target_element_id": req.target_element_id,
        "target_constraint": req.target_constraint,
        "detail": req.detail,
        "rejected_at": datetime.now(timezone.utc).isoformat(),
    }

    suggestion_triggered = False
    if req.target_element_id:
        elem = db.get(CaseElement, req.target_element_id)
        if elem is not None:
            elem.reject_count += 1
            if elem.reject_count >= 3:
                suggestions = list(elem.pending_constraint_suggestions or [])
                suggestion_text = (
                    f"[RV-2 待确认约束] 元素 {elem.element_id} 已累计被打回 {elem.reject_count} 次"
                    f"（最近原因：{req.category} - {req.detail or '无补充'}），建议补充案例约束"
                )
                suggestions.append(suggestion_text)
                elem.pending_constraint_suggestions = suggestions
                suggestion_triggered = True

    db.commit()
    db.refresh(cand)
    return cand, suggestion_triggered


def _rerun_qc_for_candidate(
    db: Session,
    cand: Candidate,
    *,
    llm_provider=None,
    allow_rewrite: bool = False,
) -> dict:
    """Re-run L1-L4 QC pipeline on an edited or regenerated Candidate.

    When `allow_rewrite=False` (human edit/save), preserves `cand.body` verbatim and never auto-rewrites.
    """
    from app.models.brand import Brand
    from app.schemas.generation import GeneratedDraft, GenerationPlan, ReferenceAttribution
    from app.services.asset_renderer import AssetRenderer
    from app.services.llm_provider import get_llm_provider
    from app.services.quality_gate import run_quality_gate_pipeline

    persona = db.get(Persona, cand.persona_id) if cand.persona_id else None
    acc = db.get(Account, cand.account_id) if cand.account_id else None
    brand_id = (persona.brand_id if persona else None) or (acc.brand_id if acc else None)
    brand = db.get(Brand, brand_id) if brand_id else None
    if brand is None:
        brand = db.scalar(select(Brand).order_by(Brand.created_at.asc()))
    if brand is None or persona is None:
        return cand.gate_report or {}

    lane = (cand.lane or "dating_story").strip()
    refs_raw = list(cand.references_data or [])
    if lane == "daily_life":
        skeleton_cid = ""
    else:
        skeleton_cid = next((r.get("case_id") for r in refs_raw if r.get("slot") == "骨架" and r.get("case_id")), None)
        if not skeleton_cid and refs_raw:
            skeleton_cid = refs_raw[0].get("case_id") or "TH-DATING-005"
        skeleton_cid = skeleton_cid or "TH-DATING-005"

    plan = GenerationPlan(
        plan_id=f"recheck-{cand.id[:8]}",
        brand_id=brand.brand_id,
        persona_id=persona.id,
        persona_key=persona.persona_key,
        account_id=cand.account_id,
        genre=cand.genre,  # type: ignore[arg-type]
        topic=cand.topic_label or "review-edit",
        skeleton_case_id=skeleton_cid,
        skeleton_usage_scope="主体",
        skeleton_valence="正向",
        skeleton_insertion="允许",
        post_type=cand.post_type,  # type: ignore[arg-type]
        embed_carrier=cand.embed_carrier,  # type: ignore[arg-type]
        fit_point=cand.fit_point,
        is_concept=cand.is_concept,
        weekly_pr_cap=4,
        weekly_pr_used=0,
        elements=[],
        inherited_constraints=list(cand.inherited_constraints or []),
    )
    draft = GeneratedDraft(
        body=cand.body,
        asset_payload=cand.asset_payload,
        embed_carrier=cand.embed_carrier,  # type: ignore[arg-type]
        fit_point=cand.fit_point,
        references=[ReferenceAttribution.model_validate(r) for r in refs_raw],
        is_concept=cand.is_concept,
        needs_product_check=cand.needs_product_check,
        downgrade_reason=cand.downgrade_reason,
        comment_angles=list(cand.comment_angles or []),
    )

    provider = llm_provider or get_llm_provider()
    original_body = cand.body
    final_draft, report = run_quality_gate_pipeline(
        db, draft, plan, brand, persona, provider, allow_rewrite=allow_rewrite, lane=lane
    )
    # Never overwrite human-edited text when allow_rewrite=False
    cand.body = final_draft.body if allow_rewrite else original_body
    cand.references_data = [r.model_dump() for r in final_draft.references]
    cand.ai_flavor_score = report.ai_flavor_score
    cand.gate_report = report.model_dump()
    cand.brand_substitution_check = report.brand_substitution_check
    if cand.review_status != "DISCARDED":
        cand.review_status = "PENDING_REVIEW" if report.passed else "GATE_BLOCKED"

    if cand.genre in {"chat-log", "profile-card"} and cand.asset_payload:
        try:
            cand.rendered_asset_url = AssetRenderer().render(cand.genre, cand.asset_payload)  # type: ignore[arg-type]
        except Exception:
            pass
    return cand.gate_report


def edit_candidate_content(
    db: Session,
    candidate_id: str,
    body: str,
    asset_payload: dict | None,
    edit_note: str,
) -> Candidate:
    """PRD-v5.1 REVIEW-3: Save previous version to version_history, apply edit, and auto re-run QC."""
    cand = db.get(Candidate, candidate_id)
    if cand is None:
        raise KeyError(f"Candidate '{candidate_id}' not found")

    history = list(cand.version_history or [])
    history.append(
        {
            "version": len(history) + 1,
            "action": "edit",
            "note": edit_note,
            "body": cand.body,
            "asset_payload": cand.asset_payload,
            "ai_flavor_score": cand.ai_flavor_score,
            "saved_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    cand.version_history = history
    cand.body = body.strip()
    cand.human_edited = True
    if asset_payload is not None:
        cand.asset_payload = asset_payload

    # Preserve exact human text — run QC check only without AI rewriting
    _rerun_qc_for_candidate(db, cand, allow_rewrite=False)
    db.commit()
    db.refresh(cand)
    return cand


def discard_candidate(db: Session, candidate_id: str, reason: str = "") -> Candidate:
    """Discard a draft cleanly (non-rejection deletion for autopilot/daily-life or manual drafts)."""
    cand = db.get(Candidate, candidate_id)
    if cand is None:
        raise KeyError(f"Candidate '{candidate_id}' not found")

    cand.review_status = "DISCARDED"
    cand.discard_reason = (reason or "人工删除草稿").strip()[:300]
    cand.discarded_at = datetime.now(timezone.utc)

    # Cancel any un-published tasks linked to this candidate
    tasks = list(
        db.scalars(
            select(PublishTask).where(
                PublishTask.candidate_id == cand.id,
                PublishTask.status.in_(("AWAITING_APPROVAL", "SCHEDULED", "RETRY_WAIT", "FAILED")),
            )
        ).all()
    )
    for t in tasks:
        t.status = "CANCELED"
        t.error_message = f"草稿已删除：{cand.discard_reason}"

    db.commit()
    db.refresh(cand)
    return cand


def regenerate_candidate_content(
    db: Session,
    candidate_id: str,
    scope: str,
    instruction: str,
) -> Candidate:
    """PRD-v5.1 REVIEW-3: Partially or fully regenerate candidate, preserve history, and auto re-run QC."""
    from app.models.brand import Brand
    from app.services.llm_provider import get_llm_provider

    cand = db.get(Candidate, candidate_id)
    if cand is None:
        raise KeyError(f"Candidate '{candidate_id}' not found")

    persona = db.get(Persona, cand.persona_id) if cand.persona_id else None
    acc = db.get(Account, cand.account_id) if cand.account_id else None
    brand_id = (persona.brand_id if persona else None) or (acc.brand_id if acc else None)
    brand = db.get(Brand, brand_id) if brand_id else None
    if brand is None or persona is None:
        raise ValueError("缺少关联的品牌包或人设配置")

    history = list(cand.version_history or [])
    history.append(
        {
            "version": len(history) + 1,
            "action": f"regenerate:{scope}",
            "note": instruction or f"局部/整条重生成 ({scope})",
            "body": cand.body,
            "asset_payload": cand.asset_payload,
            "ai_flavor_score": cand.ai_flavor_score,
            "saved_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    cand.version_history = history

    provider = get_llm_provider()
    new_body, new_asset = provider.regenerate_part(
        body=cand.body,
        asset_payload=cand.asset_payload,
        scope=scope,
        instruction=instruction,
        brand=brand,
        persona=persona,
    )
    cand.body = new_body
    if new_asset is not None:
        cand.asset_payload = new_asset

    _rerun_qc_for_candidate(db, cand, llm_provider=provider, allow_rewrite=True)
    db.commit()
    db.refresh(cand)
    return cand
