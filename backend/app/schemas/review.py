from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

RejectionCategory = Literal[
    "照搬",
    "植入生硬",
    "契合点不成立",
    "人设不符",
    "AI 味",
    "产品功能不实",
    "其他",
]


class ReviewReferenceCaseView(BaseModel):
    case_id: str
    title_zh: str
    form: str
    valence: str
    usage_scope: str
    evidence_level: str
    archive_text: str
    highlight_spans: list[list[int]] = Field(default_factory=list)


class ReviewLeftColumn(BaseModel):
    reference_cases: list[ReviewReferenceCaseView] = Field(default_factory=list)


class ReviewMiddleColumn(BaseModel):
    genre: str
    post_type: str
    body: str
    char_count: int
    embed_carrier: str
    fit_point: str | None = None
    asset_payload: dict[str, Any] | None = None
    rendered_asset_url: str | None = None
    comment_angles: list[str] = Field(default_factory=list)
    ai_flavor_score: float = 0.0


class ReviewElementBreakdown(BaseModel):
    element_id: str
    case_id: str | None = None
    role: str
    slot: str
    borrowed_and_modified: str
    grounded_span: str | None = None
    use_count: int = 0
    reject_count: int = 0
    skeptic_count: int = 0
    skeptic_warning: bool = False
    pending_constraint_suggestions: list[str] = Field(default_factory=list)


class ConstraintCheckView(BaseModel):
    constraint: str
    passed: bool


class ReviewFlags(BaseModel):
    is_concept: bool = False
    needs_product_check: bool = False
    product_check_confirmed: bool = False
    evidence_level: str = "仅首帖"
    downgrade_reason: str | None = None


class ReviewPersonaView(BaseModel):
    persona_id: str
    persona_key: str
    name: str
    backstory: str = ""
    personality_traits: list[str] = Field(default_factory=list)
    writing_style: dict[str, Any] = Field(default_factory=dict)
    must_avoid_topics: list[str] = Field(default_factory=list)
    publish_policy: dict[str, Any] = Field(default_factory=dict)
    bound_account_id: str | None = None
    bound_account_handle: str | None = None


class ReviewRightColumn(BaseModel):
    persona: ReviewPersonaView | None = None
    element_breakdown: list[ReviewElementBreakdown] = Field(default_factory=list)
    inherited_constraints_check: list[ConstraintCheckView] = Field(default_factory=list)
    flags: ReviewFlags
    gate_warnings: list[str] = Field(default_factory=list)
    gate_passed: bool = True
    gate_checks: list[dict[str, Any]] = Field(default_factory=list)
    self_audit_11: list[dict[str, Any]] = Field(default_factory=list)
    memory_conflicts: list[dict[str, Any]] = Field(default_factory=list)
    ai_flavor_score_100: int = 0
    ai_flavor_breakdown: list[dict[str, Any]] = Field(default_factory=list)
    brand_substitution_check: dict[str, Any] | None = None
    brand_version: int = 1
    version_history: list[dict[str, Any]] = Field(default_factory=list)


class ReviewDeckOut(BaseModel):
    candidate_id: str
    review_status: str
    left_column: ReviewLeftColumn
    middle_column: ReviewMiddleColumn
    right_column: ReviewRightColumn


class EditCandidateRequest(BaseModel):
    """PRD-v5.1 REVIEW-3: Directly edit body or asset_payload (auto re-runs QC & preserves history)."""

    body: str = Field(..., min_length=1, max_length=600)
    asset_payload: dict[str, Any] | None = None
    edit_note: str = "人工直接修改"


class RegenerateCandidateRequest(BaseModel):
    """PRD-v5.1 REVIEW-3: Partially or fully regenerate a candidate with optional reviewer instruction."""

    scope: Literal["hook", "ending", "brand_line", "chat_dialogue", "full"] = "hook"
    instruction: str = Field(default="", max_length=300)


class ApproveCandidateRequest(BaseModel):
    product_check_confirmed: bool = False
    schedule_publish: bool = False
    scheduled_at: datetime | None = None
    account_id: str | None = None
    allow_account_mismatch: bool = False


class RejectCandidateRequest(BaseModel):
    category: RejectionCategory
    target_element_id: str | None = None
    target_constraint: str | None = None
    detail: str = Field(default="", max_length=500)


class PublishTaskCreateRequest(BaseModel):
    candidate_id: str
    scheduled_at: datetime | None = None
    execute_immediately: bool = False
    idempotency_key: str | None = None
    apply_jitter: bool = True
    latest_publish_at: datetime | None = None


class PublishTaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    candidate_id: str | None
    account_id: str | None
    idempotency_key: str | None = None
    scheduled_at: datetime
    jitter_minutes: int = 0
    latest_publish_at: datetime | None = None
    retry_count: int = 0
    max_retries: int = 3
    brand_version: int | None = None
    persona_version: int | None = None
    status: str
    threads_container_id: str | None
    threads_post_id: str | None
    error_message: str | None
    published_at: datetime | None
    created_at: datetime
