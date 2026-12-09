import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.tenancy import TenantScoped


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class PublishTask(TenantScoped, Base):
    __tablename__ = "publish_tasks"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    candidate_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("candidates.id"), nullable=True)
    account_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("accounts.id"), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    jitter_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latest_publish_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    brand_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    persona_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="SCHEDULED")
    threads_container_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    threads_post_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_deleted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    deleted_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    locked_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    slot_key: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    approval_state: Mapped[str] = mapped_column(String(24), nullable=False, default="APPROVED")  # AWAITING | APPROVED | AUTO_APPROVED
    approval_deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_publish_tasks_tenant_idem"),
        Index("idx_publish_tasks_schedule", "status", "scheduled_at"),
    )


class ElementFeedback(TenantScoped, Base):
    __tablename__ = "element_feedbacks"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    publish_task_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("publish_tasks.id"), nullable=True)
    threads_post_id: Mapped[str] = mapped_column(String(128), nullable=False)
    post_age_days: Mapped[int] = mapped_column(Integer, nullable=False)
    views: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    likes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    replies: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reposts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    quotes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    shares: Mapped[int | None] = mapped_column(Integer, nullable=True)
    has_audience_skepticism: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
