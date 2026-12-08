"""Phase 3 async engine models: persistent jobs queue, server-side generation_plans, and transactional outbox."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.tenancy import TenantScoped
from app.models.types import JSONBCompat


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class AsyncJob(TenantScoped, Base):
    """PostgreSQL/SQLite persistent background job queue (SELECT ... FOR UPDATE SKIP LOCKED)."""

    __tablename__ = "jobs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    job_type: Mapped[str] = mapped_column(
        String(48), nullable=False, index=True
    )  # generation | generation_variants | publish | insights_collect | comments_sync | daily_followers
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="QUEUED", index=True
    )  # QUEUED | RUNNING | SUCCEEDED | FAILED | RETRY_WAIT | CANCELED
    stage: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    payload: Mapped[dict] = mapped_column(JSONBCompat, nullable=False, default=dict)
    result: Mapped[dict | None] = mapped_column(JSONBCompat, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    locked_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    quota_reserved: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    __table_args__ = (
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_jobs_tenant_idem"),
        Index("idx_jobs_poll", "status", "run_after", "job_type"),
    )


class PersistedGenerationPlan(TenantScoped, Base):
    """Server-side persisted GenerationPlan referenced by async generation jobs."""

    __tablename__ = "generation_plans"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    brand_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    persona_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    account_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    genre: Mapped[str] = mapped_column(String(32), nullable=False)
    topic: Mapped[str] = mapped_column(Text, nullable=False, default="")
    plan_payload: Mapped[dict] = mapped_column(JSONBCompat, nullable=False, default=dict)
    created_by_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class OutboxEvent(TenantScoped, Base):
    """Transactional Outbox: written in the same DB transaction as business state transitions."""

    __tablename__ = "outbox_events"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    aggregate_type: Mapped[str] = mapped_column(String(64), nullable=False)
    aggregate_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    payload: Mapped[dict] = mapped_column(JSONBCompat, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="PENDING", index=True
    )  # PENDING | DISPATCHED | FAILED
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (Index("idx_outbox_status_created", "status", "created_at"),)
