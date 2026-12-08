"""Dedicated append-only audit_logs table for tenant governance & SIEM export (§2.5.5)."""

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


class AuditLog(TenantScoped, Base):
    """Immutable, append-only tenant/workspace audit trail (secrets redacted before write)."""

    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    actor_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    actor_username: Mapped[str] = mapped_column(String(128), nullable=False)
    actor_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="user"
    )  # user | api_key | system | platform_staff
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    resource_id: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="success")  # success|warning|error|info
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    before_data: Mapped[dict | None] = mapped_column(JSONBCompat, nullable=True)
    after_data: Mapped[dict | None] = mapped_column(JSONBCompat, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(256), nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)

    __table_args__ = (
        Index("idx_audit_logs_tenant_created", "tenant_id", "workspace_id", "created_at"),
        Index("idx_audit_logs_resource", "resource_type", "resource_id"),
    )
