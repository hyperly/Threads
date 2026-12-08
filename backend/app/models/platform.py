"""Phase 5 Platform Control Plane models: global kill switch, feature flags, and tenant-granted support access."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.tenancy import TenantScoped
from app.models.types import JSONBCompat


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class PlatformSetting(Base):
    """Platform-wide key-value operational settings (kill switch, feature flags, maintenance banner)."""

    __tablename__ = "platform_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONBCompat, nullable=False, default=dict)
    updated_by: Mapped[str] = mapped_column(String(128), nullable=False, default="platform")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class SupportAccessGrant(TenantScoped, Base):
    """§2.5.4 #6 & §2.12: Time-limited (default 24h) support access explicitly granted by tenant Owner/Admin."""

    __tablename__ = "support_access_grants"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    granted_by_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    granted_by_username: Mapped[str] = mapped_column(String(128), nullable=False)
    support_staff_email: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (Index("idx_support_grants_tenant_expires", "tenant_id", "expires_at"),)
