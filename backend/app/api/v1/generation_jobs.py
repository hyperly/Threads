"""Async Generation Jobs API (§2.7): 202 Accepted + Idempotency-Key + Server-Persisted Plans + SSE Progress Stream."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, get_db
from app.core.security import AuthUser, rate_limit, require_permissions
from app.models.jobs import AsyncJob, PersistedGenerationPlan
from app.schemas.generation import GenerationPlan, GenerationPlanRequest, GenerationVariantsRequest
from app.services.assembly import build_generation_plan
from app.services.billing import enforce_workspace_quota
from app.services.job_queue import enqueue_job, process_job

router = APIRouter(prefix="/generation-jobs", tags=["async-generation-jobs"])


class GenerationJobCreateRequest(BaseModel):
    mode: Literal["single", "variants"] = "single"
    # For mode="single": supply either plan_request (server builds & persists plan) or explicit plan
    plan_request: GenerationPlanRequest | None = None
    plan: GenerationPlan | None = None
    render_asset: bool = True
    persist: bool = True
    # For mode="variants":
    variants_request: GenerationVariantsRequest | None = None
    # If True, run in FastAPI BackgroundTasks for zero-worker local dev; False leaves in DB queue for worker-generation
    dispatch_background: bool = True


class AsyncJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    job_type: str
    status: str
    stage: str
    progress: int
    idempotency_key: str | None = None
    result: dict[str, Any] | None = None
    error_message: str | None = None
    attempts: int
    max_attempts: int
    quota_reserved: int
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime


def _run_job_in_background(job_id: str) -> None:
    db = SessionLocal()
    try:
        job = db.scalar(
            select(AsyncJob)
            .where(AsyncJob.id == job_id)
            .execution_options(skip_tenant_filter=True)
        )
        if job is None or job.status not in {"QUEUED", "RETRY_WAIT"}:
            return
        job.status = "RUNNING"
        job.attempts += 1
        db.commit()
        process_job(db, job, worker_id="api-bg")
    finally:
        db.close()


@router.post(
    "",
    response_model=AsyncJobOut,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[rate_limit("generation_jobs_create", max_requests=60, window_seconds=60)],
)
def create_generation_job(
    req: GenerationJobCreateRequest,
    background_tasks: BackgroundTasks,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: AuthUser = require_permissions("generation:create"),
    db: Session = Depends(get_db),
) -> AsyncJob:
    """异步提交内容生成任务（立即返回 202 + job_id；支持 Idempotency-Key 防重复扣费与失败自动退额）。"""
    idem = (idempotency_key or "").strip() or None
    if idem:
        existing = db.scalar(select(AsyncJob).where(AsyncJob.idempotency_key == idem))
        if existing is not None:
            return existing

    if req.mode == "variants":
        if req.variants_request is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="mode='variants' 时必须提供 variants_request",
            )
        quota_units = max(1, int(req.variants_request.variant_count or 1))
        enforce_workspace_quota(db, "llm_generations", increment=quota_units)
        job, created = enqueue_job(
            db,
            job_type="generation_variants",
            payload=req.variants_request.model_dump(mode="json"),
            idempotency_key=idem,
            created_by_user_id=actor.id,
            quota_reserved=quota_units,
        )
    else:
        if req.plan is not None:
            plan_obj = req.plan
        elif req.plan_request is not None:
            try:
                plan_obj = build_generation_plan(db, req.plan_request)
            except ValueError as exc:
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
        else:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="mode='single' 时必须提供 plan_request 或 plan",
            )

        enforce_workspace_quota(db, "llm_generations", increment=1)

        # Persist generation plan server-side (§2.6)
        persisted = PersistedGenerationPlan(
            brand_id=plan_obj.brand_id,
            persona_id=plan_obj.persona_id,
            account_id=plan_obj.account_id,
            genre=plan_obj.genre,
            topic=plan_obj.topic,
            plan_payload=plan_obj.model_dump(mode="json"),
            created_by_user_id=actor.id,
        )
        db.add(persisted)
        db.flush()

        job, created = enqueue_job(
            db,
            job_type="generation",
            payload={
                "plan_id": persisted.id,
                "render_asset": req.render_asset,
                "persist": req.persist,
            },
            idempotency_key=idem,
            created_by_user_id=actor.id,
            quota_reserved=1,
        )

    if created and req.dispatch_background:
        background_tasks.add_task(_run_job_in_background, job.id)
    return job


@router.get("", response_model=list[AsyncJobOut])
def list_generation_jobs(
    limit: int = Query(default=30, ge=1, le=200),
    _actor: AuthUser = require_permissions("candidate:read"),
    db: Session = Depends(get_db),
) -> list[AsyncJob]:
    """查询当前工作区最近的异步生成任务列表。"""
    return list(
        db.scalars(
            select(AsyncJob)
            .where(AsyncJob.job_type.in_(("generation", "generation_variants")))
            .order_by(AsyncJob.created_at.desc())
            .limit(limit)
        ).all()
    )


@router.get("/{job_id}", response_model=AsyncJobOut)
def get_generation_job(
    job_id: str,
    _actor: AuthUser = require_permissions("candidate:read"),
    db: Session = Depends(get_db),
) -> AsyncJob:
    """查询指定异步生成任务的状态、阶段进度与结果（跨租户自动返回 404）。"""
    job = db.get(AsyncJob, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"GenerationJob '{job_id}' not found")
    return job


@router.get("/{job_id}/events")
async def stream_generation_job_events(
    job_id: str,
    max_polls: int = Query(default=40, ge=1, le=120),
    poll_interval: float = Query(default=0.25, ge=0.05, le=2.0),
    actor: AuthUser = require_permissions("candidate:read"),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """SSE 实时推送异步生成进度（retrieving → drafting → humanizing → gating → rendering → done）。"""
    initial = db.get(AsyncJob, job_id)
    if initial is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"GenerationJob '{job_id}' not found")

    tenant_id = actor.tenant_id
    workspace_id = actor.workspace_id
    initial_snapshot = {
        "job_id": initial.id,
        "status": initial.status,
        "stage": initial.stage,
        "progress": initial.progress,
        "error_message": initial.error_message,
        "has_result": initial.result is not None,
    }

    async def _event_stream():
        last_key = (initial_snapshot["status"], initial_snapshot["stage"], initial_snapshot["progress"])
        yield f"event: stage\ndata: {json.dumps(initial_snapshot, ensure_ascii=False)}\n\n"
        if initial_snapshot["status"] in {"SUCCEEDED", "FAILED", "CANCELED"}:
            return

        for _ in range(max_polls):
            await asyncio.sleep(poll_interval)
            s = SessionLocal()
            try:
                row = s.scalar(
                    select(AsyncJob)
                    .where(
                        AsyncJob.id == job_id,
                        AsyncJob.tenant_id == tenant_id,
                        AsyncJob.workspace_id == workspace_id,
                    )
                    .execution_options(skip_tenant_filter=True)
                )
                if row is None:
                    break
                snap = {
                    "job_id": row.id,
                    "status": row.status,
                    "stage": row.stage,
                    "progress": row.progress,
                    "error_message": row.error_message,
                    "has_result": row.result is not None,
                }
            finally:
                s.close()

            key = (snap["status"], snap["stage"], snap["progress"])
            if key != last_key:
                last_key = key
                yield f"event: stage\ndata: {json.dumps(snap, ensure_ascii=False)}\n\n"
            if snap["status"] in {"SUCCEEDED", "FAILED", "CANCELED"}:
                break

    return StreamingResponse(
        _event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
