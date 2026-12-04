from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class InsightsCollectRequest(BaseModel):
    publish_task_id: str | None = None
    post_age_days: Literal[1, 3, 7] | None = None
    dry_run: bool | None = None


class ElementFeedbackOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    publish_task_id: str | None
    threads_post_id: str
    post_age_days: int
    views: int | None = None
    likes: int
    replies: int
    reposts: int
    quotes: int
    shares: int | None = None
    has_audience_skepticism: bool
    fetched_at: datetime


class InsightsBatchResult(BaseModel):
    collected_count: int
    records: list[ElementFeedbackOut] = Field(default_factory=list)


class SkepticismReportRequest(BaseModel):
    publish_task_id: str | None = None
    threads_post_id: str | None = None
    comment_excerpt: str = Field(..., min_length=1, max_length=500)
    operator: str = "reviewer"


class SkepticismReportResponse(BaseModel):
    threads_post_id: str
    flagged_element_ids: list[str] = Field(default_factory=list)
    warning_triggered_element_ids: list[str] = Field(default_factory=list)


class ElementAnalyticsItem(BaseModel):
    element_id: str
    case_id: str
    case_title_zh: str
    role: str
    use_count: int
    reject_count: int
    skeptic_count: int
    skeptic_warning: bool
    pending_constraint_suggestions: list[str] = Field(default_factory=list)
    published_posts_count: int
    total_views: int
    total_likes: int
    total_replies: int
    total_reposts: int
    total_quotes: int
    element_score: float
    linked_post_ids: list[str] = Field(default_factory=list)


class ElementAnalyticsBoard(BaseModel):
    total_elements: int
    total_published_posts: int
    skepticism_flagged_posts: int
    items: list[ElementAnalyticsItem] = Field(default_factory=list)


class CaseReviewConclusionRequest(BaseModel):
    """FB-4: 两周复盘结论写回具体案例的 constraints 或 usage_scope，必须记录日期与依据帖子。"""

    review_date: date | None = None
    evidence_post_ids: list[str] = Field(..., min_length=1, description="依据的 Threads 帖子 ID 列表")
    new_constraints: list[str] = Field(default_factory=list)
    new_usage_scope: Literal["主体", "结构", "辅助", "互动"] | None = None
    new_insertion: Literal["允许", "有条件", "禁止"] | None = None
    resolved_element_ids: list[str] = Field(default_factory=list, description="可选：清空已处理元素的待确认建议")
    operator: str = "reviewer"
    summary_note: str = ""


class CaseReviewConclusionResponse(BaseModel):
    case_id: str
    usage_scope: str
    insertion: str
    constraints: list[str]
    audit_id: str
