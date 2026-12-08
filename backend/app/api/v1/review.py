from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import AuthUser, require_permissions
from app.models.candidate import Candidate
from app.models.tenancy import Organization
from app.services.audit_service import record_audit_event
from app.schemas.generation import CandidateOut
from app.schemas.review import (
    ApproveCandidateRequest,
    EditCandidateRequest,
    PublishTaskOut,
    RegenerateCandidateRequest,
    RejectCandidateRequest,
    ReviewDeckOut,
)
from app.services.review import (
    approve_candidate,
    build_review_deck,
    edit_candidate_content,
    regenerate_candidate_content,
    reject_candidate,
)

router = APIRouter(prefix="/candidates", tags=["review-desk"])


@router.get("/{candidate_id}/review-deck", response_model=ReviewDeckOut)
def get_review_deck(candidate_id: str, db: Session = Depends(get_db)) -> ReviewDeckOut:
    """获取三栏式人工审核台聚合数据（架构文档 §3.5）。"""

    try:
        return build_review_deck(db, candidate_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/{candidate_id}/approve")
def approve_candidate_endpoint(
    candidate_id: str,
    req: ApproveCandidateRequest,
    request: Request,
    reviewer: AuthUser = require_permissions("review:approve"),
    db: Session = Depends(get_db),
) -> dict:
    """审核通过（强校验 RV-3 产品功能确认 + 可选四眼原则防自审 + 审计留痕）。"""

    # Four-Eyes Principle (§2.5.4): enforce when enabled on tenant Organization
    if settings.api_auth_enabled:
        cand_check = db.get(Candidate, candidate_id)
        if cand_check is not None and cand_check.created_by_user_id and cand_check.created_by_user_id == reviewer.id:
            org = db.get(Organization, reviewer.tenant_id)
            if org is not None and (
                org.require_four_eyes or (org.require_four_eyes_pr and cand_check.post_type == "PR贴")
            ):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="四眼原则阻断：您是该候选稿的作者，禁止审批自己的稿件，请由其他审核员完成审批",
                )

    try:
        cand, task = approve_candidate(db, candidate_id, req)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    record_audit_event(
        db,
        actor=reviewer,
        action="review.approve",
        resource_type="candidate",
        resource_id=cand.id,
        summary=f"审核通过候选稿 {cand.id}（类型：{cand.post_type}，排期发布：{'是' if task else '否'}）",
        after={"review_status": cand.review_status, "publish_task_id": task.id if task else None},
        request=request,
        commit=True,
    )

    return {
        "candidate": CandidateOut.model_validate(cand).model_dump(mode="json"),
        "publish_task": PublishTaskOut.model_validate(task).model_dump(mode="json") if task else None,
    }


@router.post("/{candidate_id}/reject")
def reject_candidate_endpoint(
    candidate_id: str,
    req: RejectCandidateRequest,
    request: Request,
    reviewer: AuthUser = require_permissions("review:reject"),
    db: Session = Depends(get_db),
) -> dict:
    """结构化打回（强校验 RV-1 绑定元素/约束，RV-2 满 3 次自动触发约束建议，审计留痕）。"""

    try:
        cand, suggestion_triggered = reject_candidate(db, candidate_id, req)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    record_audit_event(
        db,
        actor=reviewer,
        action="review.reject",
        resource_type="candidate",
        resource_id=cand.id,
        status="warning",
        summary=f"打回候选稿 {cand.id}（原因分类：{req.category}）",
        after={"review_status": cand.review_status, "category": req.category, "detail": req.detail},
        request=request,
        commit=True,
    )

    return {
        "candidate": CandidateOut.model_validate(cand).model_dump(mode="json"),
        "constraint_suggestion_triggered": suggestion_triggered,
    }


@router.patch("/{candidate_id}/edit")
def edit_candidate_endpoint(
    candidate_id: str,
    req: EditCandidateRequest,
    db: Session = Depends(get_db),
) -> dict:
    """PRD-v5.1 REVIEW-3: 直接修改正文或配图对话，保留历史版本并自动重跑 QC 检测。"""
    try:
        cand = edit_candidate_content(db, candidate_id, req.body, req.asset_payload, req.edit_note)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return {
        "candidate": CandidateOut.model_validate(cand).model_dump(mode="json"),
        "review_deck": build_review_deck(db, cand.id).model_dump(mode="json"),
    }


@router.post("/{candidate_id}/regenerate")
def regenerate_candidate_endpoint(
    candidate_id: str,
    req: RegenerateCandidateRequest,
    db: Session = Depends(get_db),
) -> dict:
    """PRD-v5.1 REVIEW-3: 局部重生成（开头/结尾/带品牌句/对话）或整条重生成，保留历史版本并自动重跑 QC。"""
    try:
        cand = regenerate_candidate_content(db, candidate_id, req.scope, req.instruction)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    return {
        "candidate": CandidateOut.model_validate(cand).model_dump(mode="json"),
        "review_deck": build_review_deck(db, cand.id).model_dump(mode="json"),
    }
