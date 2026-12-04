from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

GenreType = Literal["short-story", "chat-log", "profile-card", "ask"]
PostType = Literal["日常贴", "PR贴"]
EmbedCarrier = Literal["文字", "界面", "无"]


class PlannedElement(BaseModel):
    element_id: str
    case_id: str
    role: str
    slot: Literal["骨架", "骨架细节", "辅助", "评论入口"]
    mechanism: str
    pattern: str
    evidence: str
    evidence_level: str = "仅首帖"
    weight: float = 1.0


class GenerationPlanRequest(BaseModel):
    brand_id: str = "duet-us"
    persona_key: str = "persona-ny-maya-01"
    genre: GenreType
    topic: str = Field(..., min_length=2, description="运营者手动提交的选题")
    want_pr: bool = False
    fit_point: str | None = Field(default=None, description="PR 贴的具体契合点，如 muay thai / vinyl collecting")
    weekly_total_posts: int = Field(default=21, ge=1)
    has_prior_context: bool = Field(default=False, description="账号是否发过前情（决定能否用 Update 开头）")
    seed: int | None = Field(default=None, description="可选随机种子，用于复现检索选择")


class GenerationPlan(BaseModel):
    plan_id: str
    brand_id: str
    persona_id: str
    persona_key: str
    account_id: str | None = None
    genre: GenreType
    topic: str
    skeleton_case_id: str
    skeleton_usage_scope: str
    skeleton_valence: str
    skeleton_insertion: str
    post_type: PostType
    embed_carrier: EmbedCarrier
    fit_point: str | None = None
    fit_point_category: str | None = None
    downgrade_reason: str | None = None
    is_concept: bool = False
    has_prior_context: bool = False
    weekly_pr_cap: int
    weekly_pr_used: int
    elements: list[PlannedElement] = Field(default_factory=list)
    inherited_constraints: list[str] = Field(default_factory=list)
    insertion_sample: dict[str, Any] | None = None
    cross_mechanisms: list[str] = Field(default_factory=list)
    memory_context: list[str] = Field(default_factory=list)


class ReferenceAttribution(BaseModel):
    element_id: str
    case_id: str | None = None
    role: str
    slot: str
    borrow_and_modify: str
    grounded_span: str | None = None


class GeneratedDraft(BaseModel):
    """Structured output returned by LLMProvider before/during gate checks."""

    body: str
    asset_payload: dict[str, Any] | None = None
    embed_carrier: EmbedCarrier = "无"
    fit_point: str | None = None
    references: list[ReferenceAttribution] = Field(default_factory=list)
    is_concept: bool = False
    needs_product_check: bool = False
    downgrade_reason: str | None = None
    comment_angles: list[str] = Field(default_factory=list)


class GateCheckDetail(BaseModel):
    rule_id: str
    layer: Literal["L1", "L2", "L3", "L4"]
    passed: bool
    message: str


class AIFlavorBreakdownItem(BaseModel):
    item_key: str
    name: str
    score: int = 0
    hits: list[str] = Field(default_factory=list)


class GateReport(BaseModel):
    passed: bool
    blocked_layer: Literal["L1", "L2", "L3", "L4"] | None = None
    ai_flavor_score: float = 0.0
    ai_flavor_score_100: int = 0
    ai_flavor_breakdown: list[AIFlavorBreakdownItem] = Field(default_factory=list)
    brand_substitution_check: dict[str, Any] | None = None
    humanizer_applied: bool = False
    self_audit_11: list[dict[str, Any]] = Field(default_factory=list)
    rewrite_attempts: int = 0
    removed_ungrounded_elements: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    checks: list[GateCheckDetail] = Field(default_factory=list)


class GenerationExecuteRequest(BaseModel):
    plan: GenerationPlan
    render_asset: bool = True
    persist: bool = True


class GenerationVariantsRequest(GenerationPlanRequest):
    variant_count: int = Field(default=3, ge=2, le=3, description="PRD-v5.1 GEN-5: 每次生成 2–3 个不同候选")
    render_asset: bool = True
    persist: bool = True


class CandidateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    account_id: str | None
    persona_id: str | None
    genre: str
    post_type: str
    body: str
    asset_payload: dict[str, Any] | None
    rendered_asset_url: str | None
    embed_carrier: str
    fit_point: str | None
    references_data: list[dict[str, Any]]
    inherited_constraints: list[str]
    is_concept: bool
    needs_product_check: bool
    product_check_confirmed: bool
    downgrade_reason: str | None
    comment_angles: list[str]
    ai_flavor_score: float
    gate_report: dict[str, Any] | None
    review_status: str
    created_at: datetime


class GenerationExecuteResponse(BaseModel):
    candidate: CandidateOut | None = None
    draft: GeneratedDraft
    gate_report: GateReport
    rendered_asset_url: str | None = None
