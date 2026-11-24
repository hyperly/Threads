from datetime import datetime, timezone

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.types import JSONBCompat


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Brand(Base):
    __tablename__ = "brands"

    brand_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    market: Mapped[str] = mapped_column(String(32), nullable=False, default="US")
    language: Mapped[str] = mapped_column(String(16), nullable=False, default="en-US")
    mission: Mapped[str] = mapped_column(Text, nullable=False, default="")
    core_values: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    brand_tone: Mapped[dict] = mapped_column(JSONBCompat, nullable=False, default=dict)
    target_audience: Mapped[str] = mapped_column(Text, nullable=False, default="")
    brand_messages: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    dos: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    donts: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    forbidden_competitors: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    safety_exclusions: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    verified_features: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    visual_assets: Mapped[dict] = mapped_column(JSONBCompat, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
