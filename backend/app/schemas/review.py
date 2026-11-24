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


class ReviewRightColumn(BaseModel):
    element_breakdown: list[ReviewElementBreakdown] = Field(default_factory=list)
    inherited_constraints_check: list[ConstraintCheckView] = Field(default_factory=list)
    flags: ReviewFlags
    gate_warnings: list[str] = Field(default_factory=list)


class ReviewDeckOut(BaseModel):
    candidate_id: str
    review_status: str
    left_column: ReviewLeftColumn
    middle_column: ReviewMiddleColumn
    right_column: ReviewRightColumn


class ApproveCandidateRequest(BaseModel):
    product_check_confirmed: bool = False
    schedule_publish: bool = False
    scheduled_at: datetime | None = None


class RejectCandidateRequest(BaseModel):
    category: RejectionCategory
    target_element_id: str | None = None
    target_constraint: str | None = None
    detail: str = Field(default="", max_length=500)


class PublishTaskCreateRequest(BaseModel):
    candidate_id: str
    scheduled_at: datetime | None = None
    execute_immediately: bool = False


class PublishTaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    candidate_id: str | None
    account_id: str | None
    scheduled_at: datetime
    status: str
    threads_container_id: str | None
    threads_post_id: str | None
    error_message: str | None
    published_at: datetime | None
    created_at: datetime
