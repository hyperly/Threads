from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.candidate import Candidate
from app.schemas.generation import (
    CandidateOut,
    GenerationExecuteRequest,
    GenerationExecuteResponse,
    GenerationPlan,
    GenerationPlanRequest,
)
from app.services.assembly import build_generation_plan
from app.services.generation_service import execute_generation_plan

router = APIRouter(tags=["generations-and-candidates"])


@router.post("/generations/plan", response_model=GenerationPlan)
def create_generation_plan(
    req: GenerationPlanRequest,
    db: Session = Depends(get_db),
) -> GenerationPlan:
    """提交选题并生成组装计划 (GenerationPlan)。"""

    try:
        return build_generation_plan(db, req)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post("/generations/execute", response_model=GenerationExecuteResponse)
def run_generation(
    req: GenerationExecuteRequest,
    db: Session = Depends(get_db),
) -> GenerationExecuteResponse:
    """根据组装计划调用大模型与渲染器，输出 Candidate 并自动过四层门禁。"""

    try:
        return execute_generation_plan(db, req)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.get("/candidates/pending", response_model=list[CandidateOut])
def list_pending_candidates(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[Candidate]:
    """获取待人工审核的 Candidate 列表。"""

    stmt = (
        select(Candidate)
        .where(Candidate.review_status == "PENDING_REVIEW")
        .order_by(Candidate.created_at.desc())
        .limit(limit)
    )
    return list(db.scalars(stmt).all())
