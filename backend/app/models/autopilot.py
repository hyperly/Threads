"""Models for AI Daily-Life Autopilot: PersonaFact (fact ledger) and HotTopic (trend radar)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.tenancy import SharedOrTenantScoped, TenantScoped
from app.models.types import JSONBCompat


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class PersonaFact(TenantScoped, Base):
    """Structured fact ledger per persona/account to prevent self-contradictions across posts."""

    __tablename__ = "persona_facts"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    persona_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("personas.id", ondelete="CASCADE"), nullable=False, index=True
    )
    account_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # identity | location | work | pet | family | relationship | health_diet | preference | opinion | routine | event | item
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="event")
    fact_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    # permanent | long_term | temporary | one_off
    durability: Mapped[str] = mapped_column(String(24), nullable=False, default="long_term")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # life_bible | published_post | comment_reply | manual
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="manual")
    source_ref_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # active | superseded | retracted
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    locked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    __table_args__ = (
        Index("idx_persona_facts_persona_status", "persona_id", "status"),
    )


class HotTopic(SharedOrTenantScoped, Base):
    """Trending topics pool (platform-shared feeds with tenant_id=NULL + tenant manual topics)."""

    __tablename__ = "hot_topics"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    market: Mapped[str] = mapped_column(String(16), nullable=False, default="US", index=True)
    # google_trends | wikimedia | manual | demo
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="manual")
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="culture")
    # safe | caution | blocked
    safety_level: Mapped[str] = mapped_column(String(16), nullable=False, default="safe")
    # active | approved | blocked | expired
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    persona_angles: Mapped[dict] = mapped_column(JSONBCompat, nullable=False, default=dict)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        Index("idx_hot_topics_market_status", "market", "status", "created_at"),
    )
