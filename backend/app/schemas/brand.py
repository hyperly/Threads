from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class BrandMessage(BaseModel):
    category: str
    granularity_rule: str
    examples: list[str] = Field(default_factory=list)


class VerifiedFeature(BaseModel):
    feature_key: str
    description: str
    allowed_claim: str


class BrandCreate(BaseModel):
    brand_id: str = Field(..., min_length=2, max_length=64)
    version: int = 1
    name: str
    category: str = "Dating app"
    website: str = ""
    market: str = "US"
    language: str = "en-US"
    mission: str = ""
    core_message: str = ""
    value_explanation: str = ""
    key_difference: str = ""
    core_values: list[str] = Field(default_factory=list)
    brand_tone: dict[str, Any] = Field(default_factory=dict)
    target_audience: str = ""
    brand_messages: list[BrandMessage] = Field(default_factory=list)
    dos: list[str] = Field(default_factory=list)
    donts: list[str] = Field(default_factory=list)
    banned_phrases: list[str] = Field(default_factory=list)
    banned_tones: list[str] = Field(default_factory=list)
    allowed_insertion_modes: list[str] = Field(default_factory=lambda: ["文字", "隐晦称呼", "界面"])
    approved_aliases: list[str] = Field(default_factory=list)
    forbidden_source_patterns: list[str] = Field(default_factory=list)
    brand_substitution_questions: list[str] = Field(default_factory=list)
    self_check_questions: list[str] = Field(default_factory=list)
    forbidden_competitors: list[str] = Field(default_factory=list)
    safety_exclusions: list[str] = Field(default_factory=list)
    verified_features: list[VerifiedFeature] = Field(default_factory=list)
    visual_assets: dict[str, Any] = Field(default_factory=dict)
    case_library_source: dict[str, Any] = Field(default_factory=dict)
    change_note: str = "初始版本"


class BrandUpdate(BaseModel):
    name: str | None = None
    category: str | None = None
    website: str | None = None
    market: str | None = None
    language: str | None = None
    mission: str | None = None
    core_message: str | None = None
    value_explanation: str | None = None
    key_difference: str | None = None
    core_values: list[str] | None = None
    brand_tone: dict[str, Any] | None = None
    target_audience: str | None = None
    brand_messages: list[BrandMessage] | None = None
    dos: list[str] | None = None
    donts: list[str] | None = None
    banned_phrases: list[str] | None = None
    banned_tones: list[str] | None = None
    allowed_insertion_modes: list[str] | None = None
    approved_aliases: list[str] | None = None
    forbidden_source_patterns: list[str] | None = None
    brand_substitution_questions: list[str] | None = None
    self_check_questions: list[str] | None = None
    forbidden_competitors: list[str] | None = None
    safety_exclusions: list[str] | None = None
    verified_features: list[VerifiedFeature] | None = None
    visual_assets: dict[str, Any] | None = None
    case_library_source: dict[str, Any] | None = None
    change_note: str = "更新品牌包配置"
    operator: str = "operator"


class BrandOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    brand_id: str
    version: int
    name: str
    category: str
    website: str
    market: str
    language: str
    mission: str
    core_message: str
    value_explanation: str
    key_difference: str
    core_values: list[str]
    brand_tone: dict[str, Any]
    target_audience: str
    brand_messages: list[dict[str, Any]]
    dos: list[str]
    donts: list[str]
    banned_phrases: list[str]
    banned_tones: list[str]
    allowed_insertion_modes: list[str]
    approved_aliases: list[str]
    forbidden_source_patterns: list[str]
    brand_substitution_questions: list[str]
    self_check_questions: list[str]
    forbidden_competitors: list[str]
    safety_exclusions: list[str]
    verified_features: list[dict[str, Any]]
    visual_assets: dict[str, Any]
    case_library_source: dict[str, Any]


class BrandVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    brand_id: str
    version: int
    snapshot: dict[str, Any]
    change_note: str
    operator: str
    created_at: datetime


class MarketPackUpsert(BaseModel):
    market_id: str = Field(..., min_length=2, max_length=32)
    name: str
    language: str = "en-US"
    timezones: list[str] = Field(default_factory=list)
    compliance_notes: str = ""
    ai_high_freq_words: list[str] = Field(default_factory=list)
    ai_template_phrases: list[str] = Field(default_factory=list)
    skepticism_keywords: list[str] = Field(default_factory=list)
    safety_exclusions: list[str] = Field(default_factory=list)
    case_search_directions: list[str] = Field(default_factory=list)


class MarketPackOut(MarketPackUpsert):
    model_config = ConfigDict(from_attributes=True)


class MetaAppConfigUpdate(BaseModel):
    app_name: str = "Threads Content Core App"
    threads_app_id: str = ""
    threads_app_secret: str | None = None  # Omit or empty to keep existing secret
    redirect_uri: str = "https://localhost:8443/callback"
    required_scopes: list[str] = Field(
        default_factory=lambda: [
            "threads_basic",
            "threads_content_publish",
            "threads_manage_insights",
            "threads_manage_replies",
            "threads_read_replies",
        ]
    )


class MetaAppConfigOut(BaseModel):
    id: str
    app_name: str
    threads_app_id: str
    threads_app_secret_masked: str
    redirect_uri: str
    required_scopes: list[str]
    updated_at: datetime


class ApiSelfTestRequest(BaseModel):
    account_id: str
    test_type: Literal["verify_token", "simulate_publish", "check_quota"]


class ApiSelfTestLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    account_id: str | None
    test_type: str
    passed: bool
    summary: str
    detail: dict[str, Any]
    created_at: datetime
