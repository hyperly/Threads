from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class PersonaCreate(BaseModel):
    persona_id: str = Field(..., description="Unique persona key, e.g. persona-ny-maya-01")
    version: int = 1
    brand_id: str | None = None
    account_id: str | None = None
    confirmation_status: str = "draft"
    display_name: str
    backstory: str = ""
    personality_traits: list[str] = Field(default_factory=list)
    tone_instructions: str = ""
    writing_style: dict[str, Any] = Field(default_factory=dict)
    allowed_genres: list[str] = Field(default_factory=list)
    allowed_skeletons: dict[str, Any] | list[str] = Field(default_factory=dict)
    must_avoid: list[str] = Field(default_factory=list)
    pr_ratio_cap: float = Field(default=0.20, ge=0.0, le=1.0)
    publish_policy: dict[str, Any] = Field(default_factory=dict)


class PersonaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    persona_key: str
    version: int
    brand_id: str | None
    account_id: str | None
    confirmation_status: str
    name: str
    backstory: str
    personality_traits: list[str]
    tone_instructions: str
    writing_style: dict[str, Any]
    allowed_genres: list[str]
    allowed_skeletons: dict[str, Any] | list[str]
    must_avoid_topics: list[str]
    pr_ratio_cap: float
    publish_policy: dict[str, Any]
