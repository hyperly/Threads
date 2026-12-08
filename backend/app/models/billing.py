from datetime import datetime, timedelta, timezone

from sqlalchemy import Boolean, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def default_renew_at() -> datetime:
    return datetime.now(timezone.utc) + timedelta(days=30)


class WorkspaceSubscription(Base):
    """SaaS subscription plan, quota overrides, and billing cycle state."""

    __tablename__ = "workspace_subscriptions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default="default")
    plan_key: Mapped[str] = mapped_column(String(32), nullable=False, default="pro")  # starter | pro | enterprise
    billing_cycle: Mapped[str] = mapped_column(String(16), nullable=False, default="monthly")  # monthly | yearly
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE")  # ACTIVE | TRIAL | PAST_DUE
    enforce_hard_limits: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    custom_llm_quota: Mapped[int | None] = mapped_column(Integer, nullable=True)
    custom_accounts_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    custom_publish_quota: Mapped[int | None] = mapped_column(Integer, nullable=True)
    custom_members_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    billing_email: Mapped[str] = mapped_column(String(160), nullable=False, default="ops@duet-team.local")
    cycle_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    cycle_renews_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=default_renew_at, nullable=False)
    updated_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
