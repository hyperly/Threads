from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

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
        ),
    )


def approve_candidate(
    db: Session,
    candidate_id: str,
    req: ApproveCandidateRequest,
) -> tuple[Candidate, PublishTask | None]:
    """RV-3: Approve candidate (enforcing product check confirmation when required)."""

    cand = db.get(Candidate, candidate_id)
    if cand is None:
        raise KeyError(f"Candidate '{candidate_id}' not found")

    if cand.needs_product_check and not req.product_check_confirmed:
        raise ValueError("RV-3 阻断：该候选涉及未确认的产品功能，必须先勾选人工核对真实产品功能")

    cand.product_check_confirmed = req.product_check_confirmed or cand.product_check_confirmed
    cand.review_status = "APPROVED"

    task: PublishTask | None = None
    if req.schedule_publish:
        task = PublishTask(
            candidate_id=cand.id,
            account_id=cand.account_id,
            scheduled_at=req.scheduled_at or datetime.now(timezone.utc),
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
