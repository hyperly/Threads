from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


# --- MEM: Post Memory & Contradiction Detection ---
class PostMemoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    account_id: str
    persona_id: str | None = None
    publish_task_id: str | None = None
    threads_post_id: str | None = None
    source_type: str
    body: str
    extracted_facts: dict = Field(default_factory=dict)
    storyline_tag: str | None = None
    opening_line: str | None = None
    insertion_phrase: str | None = None
    is_deleted: bool = False
    deleted_reason: str | None = None
    deleted_at: datetime | None = None
    created_at: datetime


class PostMemoryCreateRequest(BaseModel):
    account_id: str
    persona_id: str | None = None
    body: str = Field(min_length=1, max_length=2000)
    storyline_tag: str | None = None
    source_type: str = "MANUAL"


class PostMemoryUpdateRequest(BaseModel):
    body: str | None = None
    extracted_facts: dict | None = None
    storyline_tag: str | None = None


class MemoryContradictionItem(BaseModel):
    memory_id: str
    threads_post_id: str | None = None
    conflict_field: str
    previous_fact: str
    draft_fact: str
    source_excerpt: str
    is_deleted_post: bool = False


class ContradictionCheckRequest(BaseModel):
    account_id: str
    draft_body: str = Field(min_length=1)


class ContradictionCheckResponse(BaseModel):
    account_id: str
    has_contradiction: bool
    extracted_draft_facts: dict = Field(default_factory=dict)
    conflicts: list[MemoryContradictionItem] = Field(default_factory=list)


class MemoryImportResponse(BaseModel):
    account_id: str
    imported_count: int
    memories: list[PostMemoryOut] = Field(default_factory=list)


# --- ENGAGE: Comments, Replies & Post Deletion ---
class PostCommentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    publish_task_id: str
    account_id: str | None = None
    threads_post_id: str
    threads_comment_id: str
    author_username: str
    comment_text: str
    is_skepticism: bool
    status: str
    reply_draft: str | None = None
    reply_qc_passed: bool | None = None
    reply_qc_issues: list[str] = Field(default_factory=list)
    approved_by: str | None = None
    approved_at: datetime | None = None
    replied_threads_id: str | None = None
    replied_at: datetime | None = None
    created_at: datetime


class InboxCommentItem(PostCommentOut):
    account_handle: str = ""
    post_body_preview: str = ""
    post_type: str = ""
    post_genre: str = ""


class CommentSyncResponse(BaseModel):
    publish_task_id: str
    synced_count: int
    skepticism_detected: int
    comments: list[PostCommentOut] = Field(default_factory=list)


class ReplyApproveRequest(BaseModel):
    reply_text: str = Field(min_length=1, max_length=500)
    approved_by: str = Field(default="operator", min_length=1)
    dry_run: bool | None = None


class DeletePostRequest(BaseModel):
    reason: str = Field(min_length=2, max_length=300)
    confirm: bool = False
    dry_run: bool | None = None


class DeletePostResponse(BaseModel):
    publish_task_id: str
    threads_post_id: str | None = None
    status: str
    deleted_reason: str
    deleted_at: datetime
    memory_marked_deleted: bool


# --- DATA: Daily Followers & Published Posts Analytics (PG-10) ---
class DailyFollowerRecordRequest(BaseModel):
    account_id: str
    followers_count: int | None = Field(default=None, ge=0)
    snapshot_date: date | None = None
    dry_run: bool | None = None


class DailyFollowerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    account_id: str
    snapshot_date: date
    followers_count: int
    delta_followers: int | None = None
    created_at: datetime


class PostInsightsSnapshotOut(BaseModel):
    post_age_days: int
    views: int | None = None
    likes: int = 0
    replies: int = 0
    reposts: int = 0
    quotes: int = 0
    shares: int | None = None
    engagement: int = 0
    engagement_rate: float | None = None
    fetched_at: datetime


class PublishedPostAnalyticsItem(BaseModel):
    publish_task_id: str
    candidate_id: str | None = None
    account_id: str | None = None
    account_handle: str = ""
    threads_post_id: str | None = None
    body: str = ""
    genre: str = ""
    post_type: str = ""
    published_at: datetime | None = None
    is_deleted: bool = False
    deleted_reason: str | None = None
    latest_age_days: int | None = None
    views: int | None = None
    engagement: int = 0
    engagement_rate: float | None = None
    views_median_ratio: float | None = None
    engagement_median_ratio: float | None = None
    sample_insufficient: bool = True
    sample_count: int = 0
    pending_comments_count: int = 0
    skepticism_comments_count: int = 0
    snapshots: list[PostInsightsSnapshotOut] = Field(default_factory=list)


class PublishedPostsAnalyticsResponse(BaseModel):
    sort_by: Literal["views", "engagement", "published_at"] = "views"
    recent_window: int = 30
    min_samples: int = 5
    total_posts: int
    items: list[PublishedPostAnalyticsItem] = Field(default_factory=list)


# --- PG-01 Overview Dashboard ---
class OverviewAlertItem(BaseModel):
    severity: Literal["warning", "error"]
    category: str
    account_handle: str | None = None
    message: str


class OverviewAccountRatio(BaseModel):
    account_id: str
    handle: str
    display_name: str
    weekly_total: int
    weekly_daily_count: int
    weekly_pr_count: int
    weekly_pr_ratio: float
    pr_ratio_cap: float = 0.20
    latest_followers: int | None = None
    followers_delta: int | None = None
    recent_views_total: int = 0


class OverviewAccountHealth(BaseModel):
    account_id: str
    handle: str
    display_name: str
    avatar_url: str | None = None
    role: str = "日常号"
    status: str = "ACTIVE"
    timezone: str = "America/New_York"
    has_token: bool = False
    token_expires_at: datetime | None = None
    token_days_left: int | None = None
    token_health: Literal["healthy", "expiring", "expired", "missing"] = "missing"
    last_permission_check_at: datetime | None = None
    keepalive_status: Literal["fresh", "stale", "never"] = "never"
    published_last_24h: int = 0
    daily_quota_limit: int = 50
    circuit_open_until: datetime | None = None
    failed_tasks_7d: int = 0


class OverviewDailyTrendPoint(BaseModel):
    date: str
    published_count: int = 0
    daily_count: int = 0
    pr_count: int = 0
    views: int = 0
    engagement: int = 0
    followers_delta: int = 0


class OverviewScheduledItem(BaseModel):
    task_id: str
    account_handle: str
    scheduled_at: datetime
    status: str
    genre: str
    post_type: str
    body_preview: str


class OverviewDashboardResponse(BaseModel):
    pending_review_count: int
    pending_comments_count: int
    published_total_count: int
    trend_days: int = 7
    today_tomorrow_schedule: list[OverviewScheduledItem] = Field(default_factory=list)
    alerts: list[OverviewAlertItem] = Field(default_factory=list)
    account_ratios: list[OverviewAccountRatio] = Field(default_factory=list)
    account_health: list[OverviewAccountHealth] = Field(default_factory=list)
    daily_trends: list[OverviewDailyTrendPoint] = Field(default_factory=list)
    top_posts_by_views: list[PublishedPostAnalyticsItem] = Field(default_factory=list)
