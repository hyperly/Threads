"""Multi-tenant core models: Organizations, Workspaces, Memberships, Sessions, API Keys, OAuth States, Overrides."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.tenancy import DEFAULT_TENANT_ID, DEFAULT_WORKSPACE_ID, TenantScoped
from app.models.types import EncryptedText, JSONBCompat


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


WORKSPACE_ROLES = ("owner", "admin", "reviewer", "editor")


class Organization(Base):
    """Top-level SaaS tenant / billing organization."""

    __tablename__ = "organizations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    slug: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE")  # ACTIVE | SUSPENDED | DELETED
    dry_run_mode: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    require_four_eyes: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    require_four_eyes_pr: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class Workspace(Base):
    """Operational workspace inside an Organization (e.g. one per client brand for agencies)."""

    __tablename__ = "workspaces"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    slug: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    __table_args__ = (UniqueConstraint("tenant_id", "slug", name="uq_workspaces_tenant_slug"),)


class Membership(TenantScoped, Base):
    """Binds a User to a Workspace with a scoped role (owner | admin | reviewer | editor)."""

    __tablename__ = "memberships"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="editor")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE")  # ACTIVE | SUSPENDED
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    __table_args__ = (
        UniqueConstraint("user_id", "workspace_id", name="uq_memberships_user_workspace"),
        Index("idx_memberships_tenant_workspace", "tenant_id", "workspace_id"),
    )


class Invitation(TenantScoped, Base):
    """Single-use email invitation token (72h TTL) bound to tenant, workspace, email, and role."""

    __tablename__ = "invitations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    email: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="editor")
    token_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    invited_by_user_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class UserSession(TenantScoped, Base):
    """Server-tracked revocable session records for cookie rotation and logout enforcement."""

    __tablename__ = "user_sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(256), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ApiKey(TenantScoped, Base):
    """Tenant+workspace scoped machine API key (raw secret shown once; SHA-256 hash stored)."""

    __tablename__ = "api_keys"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    key_prefix: Mapped[str] = mapped_column(String(24), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="editor")
    scopes: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    created_by_user_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class OAuthState(TenantScoped, Base):
    """Persisted OAuth state token bound to tenant, workspace, and initiator (10m TTL, single-use)."""

    __tablename__ = "oauth_states"

    state: Mapped[str] = mapped_column(String(128), primary_key=True)
    initiated_by: Mapped[str] = mapped_column(String(64), nullable=False, default="admin")
    payload: Mapped[dict] = mapped_column(JSONBCompat, nullable=False, default=dict)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class MarketOverride(TenantScoped, Base):
    """Workspace-level overrides layered on top of platform MarketPack templates."""

    __tablename__ = "market_overrides"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    market_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("market_packs.market_id", ondelete="CASCADE"), nullable=False, index=True
    )
    compliance_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_high_freq_words: Mapped[list | None] = mapped_column(JSONBCompat, nullable=True)
    ai_template_phrases: Mapped[list | None] = mapped_column(JSONBCompat, nullable=True)
    skepticism_keywords: Mapped[list | None] = mapped_column(JSONBCompat, nullable=True)
    safety_exclusions: Mapped[list | None] = mapped_column(JSONBCompat, nullable=True)
    case_search_directions: Mapped[list | None] = mapped_column(JSONBCompat, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    __table_args__ = (UniqueConstraint("workspace_id", "market_id", name="uq_market_overrides_workspace_market"),)


class TenantMetaApp(Base):
    """Enterprise BYO Meta Threads App credentials encrypted per tenant."""

    __tablename__ = "tenant_meta_apps"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    app_name: Mapped[str] = mapped_column(String(128), nullable=False, default="Custom Threads App")
    threads_app_id: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    threads_app_secret: Mapped[str] = mapped_column(EncryptedText(), nullable=False, default="")
    redirect_uri: Mapped[str] = mapped_column(Text, nullable=False, default="")
    required_scopes: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


def ensure_default_tenant_and_workspace(db) -> tuple[Organization, Workspace]:
    """Idempotently ensure default Organization & Workspace exist (safe under any tenant filter)."""
    org = db.get(Organization, DEFAULT_TENANT_ID)
    if org is None:
        org = Organization(
            id=DEFAULT_TENANT_ID,
            name="Default Organization",
            slug="default",
            status="ACTIVE",
            dry_run_mode=True,
        )
        db.add(org)
        db.flush()

    ws = db.get(Workspace, DEFAULT_WORKSPACE_ID)
    if ws is None:
        ws = Workspace(
            id=DEFAULT_WORKSPACE_ID,
            tenant_id=org.id,
            name="Default Workspace",
            slug="default",
            status="ACTIVE",
        )
        db.add(ws)
        db.flush()

    return org, ws
