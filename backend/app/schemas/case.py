from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class DimensionAssessment(BaseModel):
    ai: str | None = None
    ai_note: str | None = None
    human: str | None = None
    human_note: str | None = None


class FiveDimAssessment(BaseModel):
    interaction: DimensionAssessment
    resonance: DimensionAssessment
    hook: DimensionAssessment
    series: DimensionAssessment
    adaptation: DimensionAssessment


class CaseSourceArchive(BaseModel):
    first_post: str = ""
    author_thread: list[str] = Field(default_factory=list)
    visible_comments: list[str] = Field(default_factory=list)
    coverage_note: str = ""
    evidence_level: str = "仅首帖"


class CaseTags(BaseModel):
    form: str = ""
    valence: str = ""


class CaseElementInput(BaseModel):
    element_id: str
    role: str
    mechanism: str
    pattern: str
    evidence: str


class CaseElementOut(CaseElementInput):
    model_config = ConfigDict(from_attributes=True)

    case_id: str
    use_count: int = 0
    reject_count: int = 0
    skeptic_count: int = 0
    pending_constraint_suggestions: list[str] = Field(default_factory=list)
    last_used_at: datetime | None = None


class CL2ManualAnswers(BaseModel):
    """CL-2 人工复读四问：四个均为 True 才入库，否则可进入负例库（CL-4）。"""

    can_understand_original: bool
    analysis_grounded_in_archive: bool
    passes_safety_exclusions: bool
    no_brand_safety_risk: bool
    route_to_negative_library: bool = False
    reviewer_note: str | None = None


class ReferenceCaseCandidateInput(BaseModel):
    """Input payload for CL-1 machine check and case admission."""

    case_id: str
    title_zh: str
    url: str = ""
    author: str = ""
    post_date: str = ""  # Validated as YYYY-MM-DD in CL-1 check #4
    market: str = "US"
    language: str = "en"
    human_confirmation: str = ""
    legacy_archetype: str | None = None
    source: CaseSourceArchive
    assessment: FiveDimAssessment
    tags: CaseTags
    usage_scope: str
    carrier: str = "无"
    insertion: str
    insertion_note: str | None = None
    constraints: list[str] = Field(default_factory=list)
    has_unresolved_conflict: bool = False
    elements: list[CaseElementInput] = Field(default_factory=list)
    usage_history: dict[str, Any] | None = None


class CaseSubmitRequest(BaseModel):
    case: ReferenceCaseCandidateInput
    cl2_answers: CL2ManualAnswers
    operator: str = "reviewer"
    campaign_market: str | None = None
    check_url_live: bool | None = None


class CL1CheckItem(BaseModel):
    code: str
    name: str
    passed: bool
    detail: str


class CL1CheckResult(BaseModel):
    case_id: str
    passed: bool
    failed_codes: list[str] = Field(default_factory=list)
    items: list[CL1CheckItem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class CaseOverrideRequest(BaseModel):
    """CL-3 人工特批放行（针对 CL-1 机检误判项，必须留痕）。"""

    case: ReferenceCaseCandidateInput
    cl2_answers: CL2ManualAnswers
    override_reason: str = Field(..., min_length=5, description="必须写明人工复核放行理由")
    operator: str = "reviewer"
    campaign_market: str | None = None
    check_url_live: bool | None = None


class ReferenceCaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    case_id: str
    title_zh: str
    url: str
    author: str
    post_date: date
    market: str
    language: str
    human_confirmation: str
    status: str
    source: dict[str, Any]
    assessment: dict[str, Any]
    form: str
    valence: str
    legacy_archetype: str | None
    usage_scope: str
    carrier: str
    insertion: str
    insertion_note: str | None
    constraints: list[str]
    has_unresolved_conflict: bool
    usage_count: int
    last_used_at: datetime | None
    elements: list[CaseElementOut] = Field(default_factory=list)


class CaseAdmissionAuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    case_id: str
    action: str
    cl1_passed: bool
    cl1_results: list[dict[str, Any]]
    cl2_answers: dict[str, Any] | None
    override_failed_items: list[str] | None
    override_reason: str | None
    operator: str
    created_at: datetime
