import uuid
from datetime import date, datetime, timezone

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.tenancy import TenantScoped
from app.models.types import JSONBCompat


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class PostMemory(TenantScoped, Base):
    """PRD-v5.1 MEM-1 ~ MEM-6: Per-account published post / reply memory & extracted facts."""

    __tablename__ = "post_memories"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    account_id: Mapped[str] = mapped_column(String(64), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False)
    persona_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("personas.id", ondelete="SET NULL"), nullable=True
    )
    publish_task_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("publish_tasks.id", ondelete="SET NULL"), nullable=True
    )
    threads_post_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    source_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PUBLISHED_POST"
    )  # PUBLISHED_POST | IMPORTED_HISTORY | REPLY | MANUAL
    body: Mapped[str] = mapped_column(Text, nullable=False)
    extracted_facts: Mapped[dict] = mapped_column(JSONBCompat, nullable=False, default=dict)
    storyline_tag: Mapped[str | None] = mapped_column(String(128), nullable=True)
    opening_line: Mapped[str | None] = mapped_column(String(256), nullable=True)
    insertion_phrase: Mapped[str | None] = mapped_column(String(256), nullable=True)
    is_deleted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    deleted_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (Index("idx_post_memories_account_created", "account_id", "created_at"),)


class PostComment(TenantScoped, Base):
    """PRD-v5.1 ENGAGE-1 ~ ENGAGE-4: Comments on own posts, AI reply drafts, and approval logs."""

    __tablename__ = "post_comments"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    publish_task_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("publish_tasks.id", ondelete="CASCADE"), nullable=False
    )
    account_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True
    )
    threads_post_id: Mapped[str] = mapped_column(String(128), nullable=False)
    threads_comment_id: Mapped[str] = mapped_column(String(128), nullable=False)
    author_username: Mapped[str] = mapped_column(String(128), nullable=False, default="unknown")
    comment_text: Mapped[str] = mapped_column(Text, nullable=False)
    is_skepticism: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PENDING"
    )  # PENDING | DRAFT_READY | REPLIED | IGNORED
    reply_draft: Mapped[str | None] = mapped_column(Text, nullable=True)
    reply_qc_passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    reply_qc_issues: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    approved_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    replied_threads_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    replied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retain_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("account_id", "threads_comment_id", name="uq_post_comments_account_comment"),
        Index("idx_post_comments_task_status", "publish_task_id", "status"),
    )


class DailyFollowerSnapshot(TenantScoped, Base):
    """PRD-v5.1 DATA-1: Daily follower count snapshot per account (cannot be backfilled)."""

    __tablename__ = "daily_follower_snapshots"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    account_id: Mapped[str] = mapped_column(String(64), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False)
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False)
    followers_count: Mapped[int] = mapped_column(Integer, nullable=False)
    delta_followers: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("account_id", "snapshot_date", name="uq_daily_follower_account_date"),
        Index("idx_daily_followers_account_date", "account_id", "snapshot_date"),
    )
