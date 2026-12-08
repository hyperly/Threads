import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.tenancy import TenantScoped
from app.models.types import EncryptedText, JSONBCompat


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class MarketPack(Base):
    """PRD-v5.1 §1.4 & Appendix A.2: Replaceable Market Pack configuration."""

    __tablename__ = "market_packs"

    market_id: Mapped[str] = mapped_column(String(32), primary_key=True)  # e.g. "US"
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    language: Mapped[str] = mapped_column(String(32), nullable=False, default="en-US")
    timezones: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    compliance_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    ai_high_freq_words: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    ai_template_phrases: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    skepticism_keywords: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    safety_exclusions: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    case_search_directions: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class MetaAppConfig(Base):
    """PRD-v5.1 API-1: Test API Meta App credentials (secret masked in API responses)."""

    __tablename__ = "meta_app_configs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default="default")
    app_name: Mapped[str] = mapped_column(String(128), nullable=False, default="Threads Content Core App")
    threads_app_id: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    threads_app_secret: Mapped[str] = mapped_column(EncryptedText(), nullable=False, default="")
    redirect_uri: Mapped[str] = mapped_column(Text, nullable=False, default="https://localhost:8443/callback")
    required_scopes: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class ApiSelfTestLog(TenantScoped, Base):
    """PRD-v5.1 API-5: Audit log for one-click Test API self-tests."""

    __tablename__ = "api_selftest_logs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    account_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    test_type: Mapped[str] = mapped_column(String(32), nullable=False)  # verify_token | simulate_publish | check_quota
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    detail: Mapped[dict] = mapped_column(JSONBCompat, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
