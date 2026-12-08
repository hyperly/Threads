"""SaaS Billing & Quota Management endpoints (/api/v1/billing/*)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import AuthUser, require_roles
from app.services.billing import get_billing_summary, update_subscription

router = APIRouter(prefix="/billing", tags=["billing-and-quotas"])


class BillingMeterItem(BaseModel):
    key: str
    label: str
    unit: str
    used: int
    limit: int
    percent: int
    status: Literal["ok", "warning", "exceeded"]


class BillingDailyUsagePoint(BaseModel):
    date: str
    llm_generations: int
    published_posts: int


class BillingPlanTier(BaseModel):
    plan_key: str
    name: str
    tagline: str
    monthly_price_usd: int
    yearly_price_usd: int
    llm_generations_limit: int
    accounts_limit: int
    published_posts_limit: int
    members_limit: int
    features: list[str]


class BillingSubscriptionOut(BaseModel):
    id: str
    plan_key: str
    plan_name: str
    billing_cycle: Literal["monthly", "yearly"]
    status: str
    price_usd_per_month: int
    enforce_hard_limits: bool
    custom_llm_quota: int | None = None
    custom_accounts_limit: int | None = None
    custom_publish_quota: int | None = None
    custom_members_limit: int | None = None
    billing_email: str
    cycle_started_at: datetime
    cycle_renews_at: datetime
    updated_by: str
    updated_at: datetime


class BillingLlmRuntimeInfo(BaseModel):
    provider: str
    model: str
    estimated_tokens_month: int
    estimated_llm_cost_usd: float


class BillingSummaryResponse(BaseModel):
    subscription: BillingSubscriptionOut
    meters: list[BillingMeterItem]
    scheduled_pending_count: int
    llm_runtime: BillingLlmRuntimeInfo
    daily_usage: list[BillingDailyUsagePoint]
    plans: list[BillingPlanTier]


class BillingSubscriptionUpdateRequest(BaseModel):
    plan_key: Literal["starter", "pro", "enterprise"] | None = None
    billing_cycle: Literal["monthly", "yearly"] | None = None
    enforce_hard_limits: bool | None = None
    billing_email: str | None = Field(default=None, max_length=160)
    custom_llm_quota: int | None = Field(default=None, ge=1, le=1_000_000)
    custom_accounts_limit: int | None = Field(default=None, ge=1, le=10_000)
    custom_publish_quota: int | None = Field(default=None, ge=1, le=1_000_000)
    custom_members_limit: int | None = Field(default=None, ge=1, le=10_000)
    clear_custom_overrides: bool = False


@router.get("/summary", response_model=BillingSummaryResponse)
def get_billing_summary_endpoint(db: Session = Depends(get_db)) -> BillingSummaryResponse:
    """获取当前工作区套餐、当月 LLM/账号/发帖/成员用量统计与近 14 日用量曲线。"""
    return BillingSummaryResponse(**get_billing_summary(db))


@router.put("/subscription", response_model=BillingSummaryResponse)
def update_billing_subscription_endpoint(
    req: BillingSubscriptionUpdateRequest,
    admin: AuthUser = require_roles("admin"),
    db: Session = Depends(get_db),
) -> BillingSummaryResponse:
    """管理员切换套餐、计费周期、配额硬限流开关或自定义企业配额上限。"""
    try:
        data = update_subscription(
            db,
            operator=admin.username,
            plan_key=req.plan_key,
            billing_cycle=req.billing_cycle,
            enforce_hard_limits=req.enforce_hard_limits,
            billing_email=req.billing_email,
            custom_llm_quota=req.custom_llm_quota,
            custom_accounts_limit=req.custom_accounts_limit,
            custom_publish_quota=req.custom_publish_quota,
            custom_members_limit=req.custom_members_limit,
            clear_custom_overrides=req.clear_custom_overrides,
        )
        return BillingSummaryResponse(**data)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
