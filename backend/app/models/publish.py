import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class PublishTask(Base):
    __tablename__ = "publish_tasks"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    candidate_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("candidates.id"), nullable=True)
    account_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("accounts.id"), nullable=True)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="SCHEDULED")
    threads_container_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    threads_post_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        Index("idx_publish_tasks_schedule", "status", "scheduled_at"),
    )


class ElementFeedback(Base):
    __tablename__ = "element_feedbacks"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    publish_task_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("publish_tasks.id"), nullable=True)
    threads_post_id: Mapped[str] = mapped_column(String(128), nullable=False)
    post_age_days: Mapped[int] = mapped_column(Integer, nullable=False)
    views: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    likes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    replies: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reposts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    quotes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    has_audience_skepticism: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
