import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.tenancy import TenantScoped
from app.models.types import EncryptedText, JSONBCompat


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


DEFAULT_SCHEDULE_CONFIG: dict = {
    "posts_per_day": 1,
    "window_start": "19:00",
    "window_end": "21:00",
    "randomize_in_window": True,
}

DEFAULT_AUTOPILOT_CONFIG: dict = {
    "posts_per_day": 1,
    "advance_hours": 18,
    "deadline_minutes_before": 30,
    "allow_hot_topics": True,
    "hot_topic_requires_confirm": True,
    "backup_count": 1,
    "weekly_rest_days": 0,
}


def default_schedule_config() -> dict:
    return dict(DEFAULT_SCHEDULE_CONFIG)


def default_autopilot_config() -> dict:
    return dict(DEFAULT_AUTOPILOT_CONFIG)


class Account(TenantScoped, Base):
    __tablename__ = "accounts"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    handle: Mapped[str] = mapped_column(String(64), nullable=False)
    threads_user_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    avatar_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    oauth_access_token: Mapped[str] = mapped_column(EncryptedText(), nullable=False, default="")
    oauth_token_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE")
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="日常号")  # 日常号 | PR号
    tester_invite_status: Mapped[str] = mapped_column(String(32), nullable=False, default="已接受")  # 未邀请 | 已邀请 | 已接受
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="America/New_York")
    schedule_config: Mapped[dict] = mapped_column(JSONBCompat, nullable=False, default=default_schedule_config)
    autopilot_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="off")  # off | review_required | auto_unless_vetoed
    autopilot_config: Mapped[dict] = mapped_column(JSONBCompat, nullable=False, default=default_autopilot_config)
    brand_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_permission_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    personas: Mapped[list["Persona"]] = relationship("Persona", back_populates="account", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("tenant_id", "handle", name="uq_accounts_tenant_handle"),
        Index(
            "uq_accounts_active_threads_user_id",
            "threads_user_id",
            unique=True,
            sqlite_where=text("threads_user_id IS NOT NULL AND status != 'DISCONNECTED'"),
            postgresql_where=text("threads_user_id IS NOT NULL AND status != 'DISCONNECTED'"),
        ),
    )


class Persona(TenantScoped, Base):
    __tablename__ = "personas"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    persona_key: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    brand_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("brands.brand_id", ondelete="SET NULL"), nullable=True
    )
    account_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=True
    )
    confirmation_status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    backstory: Mapped[str] = mapped_column(Text, nullable=False, default="")
    personality_traits: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    tone_instructions: Mapped[str] = mapped_column(Text, nullable=False, default="")
    writing_style: Mapped[dict] = mapped_column(JSONBCompat, nullable=False, default=dict)
    allowed_genres: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    allowed_skeletons: Mapped[dict | list] = mapped_column(JSONBCompat, nullable=False, default=dict)
    must_avoid_topics: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    pr_ratio_cap: Mapped[float] = mapped_column(Float, nullable=False, default=0.20)
    publish_policy: Mapped[dict] = mapped_column(JSONBCompat, nullable=False, default=dict)
    life_bible: Mapped[dict] = mapped_column(JSONBCompat, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    account: Mapped[Account | None] = relationship("Account", back_populates="personas")

    __table_args__ = (UniqueConstraint("workspace_id", "persona_key", name="uq_personas_workspace_key"),)
