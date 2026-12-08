import uuid
from datetime import date, datetime, timezone

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.tenancy import SharedOrTenantScoped, TenantScoped
from app.models.types import JSONBCompat


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class ReferenceCase(SharedOrTenantScoped, Base):
    __tablename__ = "reference_cases"

    case_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False, default="", index=True)
    title_zh: Mapped[str] = mapped_column(String(255), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    author: Mapped[str] = mapped_column(String(128), nullable=False)
    post_date: Mapped[date] = mapped_column(Date, nullable=False)
    market: Mapped[str] = mapped_column(String(32), nullable=False, default="US")
    language: Mapped[str] = mapped_column(String(16), nullable=False, default="en")
    human_confirmation: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="CANDIDATE")
    source: Mapped[dict] = mapped_column(JSONBCompat, nullable=False)
    assessment: Mapped[dict] = mapped_column(JSONBCompat, nullable=False)
    form: Mapped[str] = mapped_column(String(64), nullable=False)
    valence: Mapped[str] = mapped_column(String(16), nullable=False)
    legacy_archetype: Mapped[str | None] = mapped_column(String(64), nullable=True)
    usage_scope: Mapped[str] = mapped_column(String(32), nullable=False)
    carrier: Mapped[str] = mapped_column(String(32), nullable=False, default="无")
    insertion: Mapped[str] = mapped_column(String(32), nullable=False)
    insertion_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    constraints: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    has_unresolved_conflict: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    usage_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    elements: Mapped[list["CaseElement"]] = relationship(
        "CaseElement", back_populates="reference_case", cascade="all, delete-orphan"
    )

    def __init__(self, **kwargs):
        if not kwargs.get("code") and kwargs.get("case_id"):
            kwargs["code"] = kwargs["case_id"]
        super().__init__(**kwargs)

    __table_args__ = (
        Index("idx_ref_cases_usage", "usage_scope", "insertion", "status"),
        UniqueConstraint("workspace_id", "code", name="uq_ref_cases_workspace_code"),
    )


class CaseElement(SharedOrTenantScoped, Base):
    __tablename__ = "case_elements"

    element_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    case_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("reference_cases.case_id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    mechanism: Mapped[str] = mapped_column(Text, nullable=False)
    pattern: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[str] = mapped_column(Text, nullable=False)
    use_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reject_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skeptic_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pending_constraint_suggestions: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    reference_case: Mapped[ReferenceCase] = relationship("ReferenceCase", back_populates="elements")

    __table_args__ = (
        Index("idx_elements_lookup", "role", "last_used_at"),
    )


class CaseAdmissionAudit(TenantScoped, Base):
    """Audit trail for CL-1 machine checks, CL-2 manual review, CL-3 overrides, and CL-4 negative routing."""

    __tablename__ = "case_admission_audits"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    case_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(32), nullable=False)  # CHECK, ADMIT, NEGATIVE, OVERRIDE, REJECT
    cl1_passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cl1_results: Mapped[list] = mapped_column(JSONBCompat, nullable=False, default=list)
    cl2_answers: Mapped[dict | None] = mapped_column(JSONBCompat, nullable=True)
    override_failed_items: Mapped[list | None] = mapped_column(JSONBCompat, nullable=True)
    override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    operator: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class InsertionLanguageSample(SharedOrTenantScoped, Base):
    """Duet-Threads-2026-11-25 INSERTION LANGUAGE LIBRARY (21 samples: real competitor samples + team templates)."""

    __tablename__ = "insertion_language_samples"

    sample_id: Mapped[str] = mapped_column(String(32), primary_key=True)  # e.g. IL-001 .. IL-021
    brand_source: Mapped[str] = mapped_column(String(64), nullable=False, default="Duet")
    is_team_template: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    author: Mapped[str | None] = mapped_column(String(128), nullable=True)
    published_label: Mapped[str | None] = mapped_column(String(64), nullable=True)
    excerpt: Mapped[str] = mapped_column(Text, nullable=False)
    mention_pattern: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    mention_position: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    tone: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    why_natural: Mapped[str] = mapped_column(Text, nullable=False, default="")
    reusable_rule: Mapped[str] = mapped_column(Text, nullable=False, default="")
    avoid: Mapped[str] = mapped_column(Text, nullable=False, default="")
    use_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class CaseUsageLog(TenantScoped, Base):
    """P0-3: Tracks every published/referenced usage of a ReferenceCase with account & post snapshot."""

    __tablename__ = "case_usage_logs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    case_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("reference_cases.case_id", ondelete="CASCADE"), nullable=False, index=True
    )
    account_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True
    )
    candidate_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("candidates.id", ondelete="SET NULL"), nullable=True
    )
    publish_task_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("publish_tasks.id", ondelete="SET NULL"), nullable=True
    )
    threads_post_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    post_type: Mapped[str] = mapped_column(String(32), nullable=False, default="日常贴")
    body_preview: Mapped[str] = mapped_column(String(280), nullable=False, default="")
    used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)

    __table_args__ = (
        UniqueConstraint("case_id", "publish_task_id", name="uq_case_usage_case_task"),
    )
