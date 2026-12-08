import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.tenancy import TenantScoped
from app.models.types import JSONBCompat


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class Brand(TenantScoped, Base):
    __tablename__ = "brands"

    brand_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), nullable=False, default="", index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    category: Mapped[str] = mapped_column(String(128), nullable=False, default="Dating app")
    website: Mapped[str] = mapped_column(Text, nullable=False, default="")
    market: Mapped[str] = mapped_column(String(32), nullable=False, default="US")
    language: Mapped[str] = mapped_column(String(16), nullable=False, default="en-US")
    mission: Mapped[str] = mapped_column(Text, nullable=False, default="")
    core_message: Mapped[str] = mapped_column(Text, nullable=False, default="")
    value_explanation: Mapped[str] = mapped_column(Text, nullable=False, default="")
    key_difference: Mapped[str] = mapped_column(Text, nullable=False, default="")
    core_values: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    brand_tone: Mapped[dict] = mapped_column(JSONBCompat, nullable=False, default=dict)
    target_audience: Mapped[str] = mapped_column(Text, nullable=False, default="")
    brand_messages: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    dos: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    donts: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    banned_phrases: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    banned_tones: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    allowed_insertion_modes: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    approved_aliases: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    forbidden_source_patterns: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    brand_substitution_questions: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    self_check_questions: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    forbidden_competitors: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    safety_exclusions: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    verified_features: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    visual_assets: Mapped[dict] = mapped_column(JSONBCompat, nullable=False, default=dict)
    case_library_source: Mapped[dict] = mapped_column(JSONBCompat, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    def __init__(self, **kwargs):
        if not kwargs.get("slug") and kwargs.get("brand_id"):
            kwargs["slug"] = kwargs["brand_id"]
        super().__init__(**kwargs)

    __table_args__ = (UniqueConstraint("workspace_id", "slug", name="uq_brands_workspace_slug"),)


class BrandVersion(TenantScoped, Base):
    """PRD-v5.1 BRAND-4: Immutable version snapshots of a Brand Pack for diff & rollback."""

    __tablename__ = "brand_versions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    brand_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("brands.brand_id", ondelete="CASCADE"), nullable=False, index=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSONBCompat, nullable=False)
    change_note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    operator: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
