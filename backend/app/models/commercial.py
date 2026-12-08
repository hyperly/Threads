"""Phase 4 commercialization models: LLM usage metering, Tenant BYOK config, Prompt versioning, Meta data deletion."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.tenancy import SharedOrTenantScoped, TenantScoped
from app.models.types import EncryptedText, JSONBCompat


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class TenantLlmConfig(Base):
    """Per-tenant LLM provider routing, enterprise BYOK encrypted key, and daily/monthly spend caps (§2.9)."""

    __tablename__ = "tenant_llm_configs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    provider: Mapped[str] = mapped_column(
        String(32), nullable=False, default="deepseek"
    )  # deepseek | openai | anthropic | azure | mock
    model: Mapped[str] = mapped_column(String(128), nullable=False, default="deepseek-chat")
    base_url: Mapped[str] = mapped_column(Text, nullable=False, default="")
    fallback_provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    fallback_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    api_key_encrypted: Mapped[str] = mapped_column(EncryptedText(), nullable=False, default="")
    use_byok: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    daily_token_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    monthly_budget_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class UsageRecord(TenantScoped, Base):
    """Per-request LLM token & estimated cost metering record (§2.9)."""

    __tablename__ = "usage_records"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    provider: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    operation: Mapped[str] = mapped_column(
        String(48), nullable=False, default="generate_draft"
    )  # generate_draft | rewrite_ai_flavor | regenerate_part | draft_comment_reply
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    used_byok: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    prompt_template_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)

    __table_args__ = (Index("idx_usage_records_tenant_created", "tenant_id", "workspace_id", "created_at"),)


class PromptTemplate(SharedOrTenantScoped, Base):
    """Versioned system prompt templates (platform-default when tenant_id IS NULL, or tenant-custom) (§2.9)."""

    __tablename__ = "prompt_templates"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)  # e.g. draft_generation | humanizer_rewrite
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (UniqueConstraint("tenant_id", "key", "version", name="uq_prompt_templates_tenant_key_ver"),)


class DataDeletionRequest(Base):
    """Meta App Review compliance: tracks Threads Data Deletion Callback confirmation codes (§2.8)."""

    __tablename__ = "data_deletion_requests"

    confirmation_code: Mapped[str] = mapped_column(String(64), primary_key=True)
    threads_user_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="COMPLETED")
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    detail: Mapped[dict] = mapped_column(JSONBCompat, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
