from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.generation import CandidateOut
from app.schemas.review import (
    ApproveCandidateRequest,
    PublishTaskOut,
    RejectCandidateRequest,
    ReviewDeckOut,
)
from app.services.review import approve_candidate, build_review_deck, reject_candidate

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
    db: Session = Depends(get_db),
) -> dict:
    """审核通过（强校验 RV-3 产品功能确认，可选创建发布任务）。"""

    try:
        cand, task = approve_candidate(db, candidate_id, req)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    return {
        "candidate": CandidateOut.model_validate(cand).model_dump(mode="json"),
        "publish_task": PublishTaskOut.model_validate(task).model_dump(mode="json") if task else None,
    }


@router.post("/{candidate_id}/reject")
def reject_candidate_endpoint(
    candidate_id: str,
    req: RejectCandidateRequest,
    db: Session = Depends(get_db),
) -> dict:
    """结构化打回（强校验 RV-1 绑定元素/约束，RV-2 满 3 次自动触发约束建议）。"""

    try:
        cand, suggestion_triggered = reject_candidate(db, candidate_id, req)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    return {
        "candidate": CandidateOut.model_validate(cand).model_dump(mode="json"),
        "constraint_suggestion_triggered": suggestion_triggered,
    }
