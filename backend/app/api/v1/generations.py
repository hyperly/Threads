import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import AuthUser, rate_limit, require_auth
from app.models.candidate import Candidate
from app.schemas.generation import (
    CandidateOut,
    GenerationExecuteRequest,
    GenerationExecuteResponse,
    GenerationPlan,
    GenerationPlanRequest,
    GenerationVariantsRequest,
)
from app.services.assembly import build_generation_plan
from app.services.billing import enforce_workspace_quota
from app.services.generation_service import execute_generation_plan, generate_multiple_variants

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


@router.post(
    "/generations/execute",
    response_model=GenerationExecuteResponse,
    dependencies=[rate_limit("generations_execute", max_requests=60, window_seconds=60)],
)
def run_generation(
    req: GenerationExecuteRequest,
    current_user: AuthUser = Depends(require_auth),
    db: Session = Depends(get_db),
) -> GenerationExecuteResponse:
    """根据组装计划调用大模型与渲染器，输出 Candidate 并自动过四层门禁。"""

    enforce_workspace_quota(db, "llm_generations", increment=1)
    try:
        return execute_generation_plan(db, req, created_by_user_id=current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        if code == 402:
            detail = "LLM 调用失败 (402 Payment Required)：当前 DeepSeek API Key 余额不足。请充值、更换 Key，或在 backend/.env 中将 LLM_PROVIDER 改为 mock。"
        else:
            detail = f"LLM 上游接口返回 HTTP {code}: {exc.response.text[:200]}"
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=detail) from exc
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"LLM 网络请求失败或超时: {exc}",
        ) from exc


@router.post(
    "/generations/variants",
    dependencies=[rate_limit("generations_variants", max_requests=30, window_seconds=60)],
)
def generate_variants(
    req: GenerationVariantsRequest,
    current_user: AuthUser = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    """PRD-v5.1 GEN-5: 一次生成 2–3 个不同变体并全部过 QC 门禁。"""

    enforce_workspace_quota(db, "llm_generations", increment=max(1, int(req.variant_count or 1)))
    try:
        variants = generate_multiple_variants(db, req, created_by_user_id=current_user.id)
        return {"variant_count": len(variants), "variants": variants}
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        detail = (
            "LLM 调用失败 (402 Payment Required)：API Key 余额不足。"
            if code == 402
            else f"LLM 上游接口返回 HTTP {code}: {exc.response.text[:200]}"
        )
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=detail) from exc
    except httpx.RequestError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"LLM 网络请求失败: {exc}") from exc


@router.get("/candidates/pending", response_model=list[CandidateOut])
def list_pending_candidates(
    limit: int = Query(default=50, ge=1, le=200),
    include_blocked: bool = Query(default=False, description="是否包含门禁阻断/需人工改写 (GATE_BLOCKED) 的候选稿"),
    db: Session = Depends(get_db),
) -> list[Candidate]:
    """获取待人工审核的 Candidate 列表（可选包含需人工改写的 GATE_BLOCKED 候选）。"""

    statuses = ["PENDING_REVIEW", "GATE_BLOCKED"] if include_blocked else ["PENDING_REVIEW"]
    stmt = (
        select(Candidate)
        .where(Candidate.review_status.in_(statuses))
        .order_by(Candidate.created_at.desc())
        .limit(limit)
    )
    return list(db.scalars(stmt).all())


@router.get("/candidates", response_model=list[CandidateOut])
def list_all_candidates(
    response: Response,
    review_status: str | None = Query(default=None),
    post_type: str | None = Query(default=None),
    genre: str | None = Query(default=None),
    account_id: str | None = Query(default=None),
    q: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[Candidate]:
    """稿件库：查询全部候选稿件（待审 / 需修改 / 已通过 / 已打回），支持多维筛选、关键词搜索与服务端分页。"""

    filters = []
    if review_status:
        statuses = [s.strip() for s in review_status.split(",") if s.strip()]
        if statuses:
            filters.append(Candidate.review_status.in_(statuses))
    if post_type:
        filters.append(Candidate.post_type == post_type)
    if genre:
        filters.append(Candidate.genre == genre)
    if account_id:
        filters.append(Candidate.account_id == account_id)
    if q and q.strip():
        filters.append(Candidate.body.ilike(f"%{q.strip()}%"))

    total = db.scalar(select(func.count(Candidate.id)).where(*filters)) or 0
    response.headers["X-Total-Count"] = str(total)

    stmt = (
        select(Candidate)
        .where(*filters)
        .order_by(Candidate.created_at.desc())
        .offset(offset)
        .limit(limit)
    )
    return list(db.scalars(stmt).all())
