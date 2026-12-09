import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.tenancy import TenantScoped
from app.models.types import JSONBCompat


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class Candidate(TenantScoped, Base):
    __tablename__ = "candidates"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    created_by_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    account_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("accounts.id"), nullable=True)
    persona_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("personas.id"), nullable=True)
    genre: Mapped[str] = mapped_column(String(32), nullable=False)
    post_type: Mapped[str] = mapped_column(String(32), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    asset_payload: Mapped[dict | None] = mapped_column(JSONBCompat, nullable=True)
    rendered_asset_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    embed_carrier: Mapped[str] = mapped_column(String(32), nullable=False, default="无")
    fit_point: Mapped[str | None] = mapped_column(Text, nullable=True)
    references_data: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    inherited_constraints: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    is_concept: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    needs_product_check: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    product_check_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    downgrade_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    comment_angles: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    ai_flavor_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    gate_report: Mapped[dict | None] = mapped_column(JSONBCompat, nullable=True)
    brand_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    prompt_template_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    version_history: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    brand_substitution_check: Mapped[dict | None] = mapped_column(JSONBCompat, nullable=True)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING_REVIEW")
    rejection_reason: Mapped[dict | None] = mapped_column(JSONBCompat, nullable=True)
    # Daily-life autopilot metadata (isolated from existing dating_story / STUDIO flow)
    origin: Mapped[str] = mapped_column(String(24), nullable=False, default="STUDIO")  # STUDIO | AUTOPILOT
    lane: Mapped[str] = mapped_column(String(24), nullable=False, default="dating_story")  # dating_story | daily_life
    topic_source: Mapped[str | None] = mapped_column(String(32), nullable=True)
    topic_label: Mapped[str | None] = mapped_column(String(256), nullable=True)
    hot_topic_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    risk_level: Mapped[str] = mapped_column(String(16), nullable=False, default="low")  # low | medium | high
    risk_reasons: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    introduced_facts: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    human_edited: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    slot_group_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    discard_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    discarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        Index("idx_candidates_status", "review_status", "created_at"),
    )
