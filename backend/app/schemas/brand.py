from typing import Any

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
    brand_id: str
    version: int = 1
    name: str
    market: str = "US"
    language: str = "en-US"
    mission: str = ""
    core_values: list[str] = Field(default_factory=list)
    brand_tone: dict[str, Any] = Field(default_factory=dict)
    target_audience: str = ""
    brand_messages: list[BrandMessage] = Field(default_factory=list)
    dos: list[str] = Field(default_factory=list)
    donts: list[str] = Field(default_factory=list)
    forbidden_competitors: list[str] = Field(default_factory=list)
    safety_exclusions: list[str] = Field(default_factory=list)
    verified_features: list[VerifiedFeature] = Field(default_factory=list)
    visual_assets: dict[str, Any] = Field(default_factory=dict)


class BrandOut(BrandCreate):
    model_config = ConfigDict(from_attributes=True)
