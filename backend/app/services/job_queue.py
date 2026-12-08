"""Transactional PostgreSQL/SQLite persistent job queue (`SELECT ... FOR UPDATE SKIP LOCKED`) & worker engine."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Sequence

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.tenancy import DEFAULT_TENANT_ID, DEFAULT_WORKSPACE_ID, tenant_context
from app.models.jobs import AsyncJob, OutboxEvent, PersistedGenerationPlan
from app.schemas.generation import GenerationExecuteRequest, GenerationPlan, GenerationVariantsRequest
from app.services.asset_renderer import AssetRenderer
from app.services.generation_service import execute_generation_plan, generate_multiple_variants
from app.services.threads_publisher import execute_publish_task, sanitize_error_message

logger = logging.getLogger("threads.job_queue")


def enqueue_job(
    db: Session,
    *,
    job_type: str,
    payload: dict[str, Any],
    idempotency_key: str | None = None,
    run_after: datetime | None = None,
    created_by_user_id: str | None = None,
    quota_reserved: int = 0,
    max_attempts: int = 3,
    tenant_id: str | None = None,
    workspace_id: str | None = None,
    commit: bool = True,
) -> tuple[AsyncJob, bool]:
    """Idempotently enqueue a background job into the `jobs` table. Returns (job, created)."""
    eff_tid = tenant_id or db.info.get("tenant_id") or DEFAULT_TENANT_ID
    eff_wid = workspace_id or db.info.get("workspace_id") or DEFAULT_WORKSPACE_ID

    idem = (idempotency_key or "").strip() or None
    if idem is not None:
        existing = db.scalar(
            select(AsyncJob)
            .where(AsyncJob.tenant_id == eff_tid, AsyncJob.idempotency_key == idem)
            .execution_options(skip_tenant_filter=True)
        )
        if existing is not None:
            return existing, False

    job = AsyncJob(
        tenant_id=eff_tid,
        workspace_id=eff_wid,
        job_type=job_type,
        status="QUEUED",
        stage="queued",
        progress=0,
        idempotency_key=idem,
        payload=payload,
        run_after=run_after or datetime.now(timezone.utc),
        created_by_user_id=created_by_user_id,
        quota_reserved=quota_reserved,
        max_attempts=max(1, max_attempts),
    )
    db.add(job)
    if commit:
        db.commit()
        db.refresh(job)
    else:
        db.flush()
    return job, True


def claim_next_job(
    db: Session,
    *,
    worker_id: str,
    job_types: Sequence[str] | None = None,
    now: datetime | None = None,
) -> AsyncJob | None:
    """Atomically claim the oldest runnable job (PG FOR UPDATE SKIP LOCKED; SQLite conditional UPDATE)."""
    ref_now = now or datetime.now(timezone.utc)
    is_pg = db.bind is not None and db.bind.dialect.name == "postgresql"

    stmt = (
        select(AsyncJob)
        .where(
            AsyncJob.status.in_(("QUEUED", "RETRY_WAIT")),
            AsyncJob.run_after <= ref_now,
        )
        .order_by(AsyncJob.run_after.asc(), AsyncJob.created_at.asc())
        .limit(1)
        .execution_options(skip_tenant_filter=True)
    )
    if job_types:
        stmt = stmt.where(AsyncJob.job_type.in_(list(job_types)))
    if is_pg:
        stmt = stmt.with_for_update(skip_locked=True)

    candidate = db.scalar(stmt)
    if candidate is None:
        return None

    claimed_id = db.execute(
        update(AsyncJob)
        .where(
            AsyncJob.id == candidate.id,
            AsyncJob.status.in_(("QUEUED", "RETRY_WAIT")),
        )
        .values(
            status="RUNNING",
            locked_by=worker_id,
            locked_at=ref_now,
            started_at=candidate.started_at or ref_now,
            attempts=candidate.attempts + 1,
        )
        .returning(AsyncJob.id)
    ).scalar_one_or_none()
    db.commit()
    if claimed_id is None:
        return None

    return db.scalar(
        select(AsyncJob)
        .where(AsyncJob.id == claimed_id)
        .execution_options(skip_tenant_filter=True)
    )


def _update_stage(db: Session, job: AsyncJob, stage: str, progress: int) -> None:
    job.stage = stage
    job.progress = progress
    db.commit()


def process_job(
    db: Session,
    job: AsyncJob,
    *,
    worker_id: str | None = None,
    now: datetime | None = None,
) -> AsyncJob:
    """Execute a claimed AsyncJob inside its strict tenant+workspace isolation context."""
    eff_worker = worker_id or job.locked_by or f"worker-{uuid.uuid4().hex[:8]}"
    ref_now = now or datetime.now(timezone.utc)

    with tenant_context(db, tenant_id=job.tenant_id, workspace_id=job.workspace_id):
        try:
            payload = dict(job.payload or {})
            if job.job_type == "generation":
                _update_stage(db, job, "retrieving", 15)
                plan_id = payload.get("plan_id")
                if plan_id:
                    plan_row = db.get(PersistedGenerationPlan, plan_id)
                    if plan_row is None:
                        raise ValueError(f"PersistedGenerationPlan '{plan_id}' 不存在")
                    plan_obj = GenerationPlan.model_validate(plan_row.plan_payload)
                else:
                    plan_obj = GenerationPlan.model_validate(payload["plan"])

                _update_stage(db, job, "drafting", 40)
                renderer = AssetRenderer(tenant_id=job.tenant_id)
                _update_stage(db, job, "gating", 70)
                exec_res = execute_generation_plan(
                    db,
                    GenerationExecuteRequest(
                        plan=plan_obj,
                        render_asset=bool(payload.get("render_asset", True)),
                        persist=bool(payload.get("persist", True)),
                    ),
                    asset_renderer=renderer,
                    created_by_user_id=job.created_by_user_id,
                )
                _update_stage(db, job, "rendering", 90)
                job.result = exec_res.model_dump(mode="json")
                job.status = "SUCCEEDED"
                job.stage = "done"
                job.progress = 100
                job.error_message = None
                job.finished_at = datetime.now(timezone.utc)
                db.add(
                    OutboxEvent(
                        tenant_id=job.tenant_id,
                        workspace_id=job.workspace_id,
                        event_type="generation.completed",
                        aggregate_type="job",
                        aggregate_id=job.id,
                        payload={
                            "job_id": job.id,
                            "candidate_id": exec_res.candidate.id if exec_res.candidate else None,
                        },
                    )
                )
                db.commit()
                db.refresh(job)
                return job

            if job.job_type == "generation_variants":
                _update_stage(db, job, "retrieving", 15)
                var_req = GenerationVariantsRequest.model_validate(payload)
                _update_stage(db, job, "drafting", 45)
                renderer = AssetRenderer(tenant_id=job.tenant_id)
                variants = generate_multiple_variants(
                    db,
                    var_req,
                    asset_renderer=renderer,
                    created_by_user_id=job.created_by_user_id,
                )
                _update_stage(db, job, "rendering", 90)
                job.result = {"variant_count": len(variants), "variants": variants}
                job.status = "SUCCEEDED"
                job.stage = "done"
                job.progress = 100
                job.error_message = None
                job.finished_at = datetime.now(timezone.utc)
                db.add(
                    OutboxEvent(
                        tenant_id=job.tenant_id,
                        workspace_id=job.workspace_id,
                        event_type="generation.variants_completed",
                        aggregate_type="job",
                        aggregate_id=job.id,
                        payload={"job_id": job.id, "variant_count": len(variants)},
                    )
                )
                db.commit()
                db.refresh(job)
                return job

            if job.job_type == "publish":
                task_id = str(payload["publish_task_id"])
                _update_stage(db, job, "claiming", 25)
                _update_stage(db, job, "publishing", 65)
                task = execute_publish_task(
                    db,
                    task_id,
                    dry_run=payload.get("dry_run"),
                    now=ref_now,
                    worker_id=eff_worker,
                    defer_retries=True,
                )
                job.result = {
                    "publish_task_id": task.id,
                    "status": task.status,
                    "threads_post_id": task.threads_post_id,
                    "error_message": task.error_message,
                }
                job.status = "SUCCEEDED" if task.status in {"PUBLISHED", "EXPIRED", "RETRY_WAIT"} else "FAILED"
                job.stage = "done" if job.status == "SUCCEEDED" else "failed"
                job.progress = 100
                job.error_message = task.error_message if job.status == "FAILED" else None
                job.finished_at = datetime.now(timezone.utc)
                db.commit()
                db.refresh(job)
                return job

            raise ValueError(f"Unsupported job_type: {job.job_type}")
        except Exception as exc:
            safe_err = sanitize_error_message(str(exc))
            job.error_message = safe_err
            if job.attempts < job.max_attempts and job.job_type in {"publish", "insights_collect", "comments_sync"}:
                delay_sec = 30 * (2 ** max(0, job.attempts - 1))
                job.status = "RETRY_WAIT"
                job.stage = "retry_wait"
                job.locked_by = None
                job.locked_at = None
                job.run_after = datetime.now(timezone.utc) + timedelta(seconds=delay_sec)
            else:
                # Refund pre-reserved quota on terminal failure (§2.7)
                job.quota_reserved = 0
                job.status = "FAILED"
                job.stage = "failed"
                job.finished_at = datetime.now(timezone.utc)
                db.add(
                    OutboxEvent(
                        tenant_id=job.tenant_id,
                        workspace_id=job.workspace_id,
                        event_type="job.failed",
                        aggregate_type="job",
                        aggregate_id=job.id,
                        payload={"job_id": job.id, "job_type": job.job_type, "error": safe_err},
                    )
                )
            db.commit()
            db.refresh(job)
            return job


def run_worker_once(
    db: Session,
    *,
    worker_id: str | None = None,
    job_types: Sequence[str] | None = None,
    now: datetime | None = None,
) -> AsyncJob | None:
    """Claim and process a single runnable job; return processed AsyncJob or None if queue is empty."""
    eff_worker = worker_id or f"worker-{uuid.uuid4().hex[:8]}"
    job = claim_next_job(db, worker_id=eff_worker, job_types=job_types, now=now)
    if job is None:
        return None
    return process_job(db, job, worker_id=eff_worker, now=now)
