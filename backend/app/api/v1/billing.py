"""SaaS Billing & Quota Management endpoints (/api/v1/billing/*)."""

from __future__ import annotations

from datetime import datetime
import json
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import AuthUser, require_permissions, require_roles
from app.services.audit_service import record_audit_event
from app.services.billing import (
    ALL_PLANS_CATALOG,
    PLAN_CATALOG,
    get_billing_summary,
    get_or_create_subscription,
    process_stripe_webhook_event,
    update_subscription,
    verify_stripe_webhook_signature,
)
from app.services.stripe_client import (
    create_stripe_billing_portal_session,
    create_stripe_checkout_session as stripe_create_checkout,
)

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
    plan_key: Literal["trial", "starter", "pro", "business", "enterprise"] | None = None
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


class StripeCheckoutRequest(BaseModel):
    plan_key: Literal["pro", "business", "enterprise"] = "pro"
    billing_cycle: Literal["monthly", "yearly"] = "monthly"


@router.get("/tiers")
def list_all_commercial_tiers() -> dict:
    """返回完整四档商业套餐目录（Trial 14天 / Pro / Business / Enterprise）。"""
    return {
        "tiers": [
            ALL_PLANS_CATALOG["trial"],
            PLAN_CATALOG["pro"],
            ALL_PLANS_CATALOG["business"],
            PLAN_CATALOG["enterprise"],
        ]
    }


class StripePortalRequest(BaseModel):
    customer_id: str | None = Field(default=None, max_length=128)
    return_url: str | None = Field(default=None, max_length=512)


@router.post("/checkout-session")
def create_stripe_checkout_session(
    req: StripeCheckoutRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: AuthUser = require_permissions("billing:manage"),
    db: Session = Depends(get_db),
) -> dict:
    """调用 Stripe REST API 生成真实订阅结账会话（未配置 STRIPE_SECRET_KEY 时自动降级为模拟预览链接）。"""
    sub = get_or_create_subscription(db)
    try:
        result = stripe_create_checkout(
            tenant_id=actor.tenant_id,
            workspace_id=actor.workspace_id,
            plan_key=req.plan_key,
            billing_cycle=req.billing_cycle,
            customer_email=sub.billing_email,
            idempotency_key=idempotency_key,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    record_audit_event(
        db,
        actor=actor,
        action="billing.checkout_session",
        resource_type="workspace_subscription",
        resource_id=sub.id,
        summary=f"发起 Stripe 订阅结账（{req.plan_key}/{req.billing_cycle}，模式：{result['mode']}）",
        after={"plan_key": req.plan_key, "billing_cycle": req.billing_cycle, "mode": result["mode"]},
        request=request,
        commit=True,
    )
    return result


@router.post("/portal-session")
def create_stripe_portal_session_endpoint(
    req: StripePortalRequest,
    actor: AuthUser = require_permissions("billing:manage"),
    db: Session = Depends(get_db),
) -> dict:
    """生成 Stripe 客户账单门户链接（供付费客户自助下载发票、更换银行卡或管理订阅）。"""
    sub = get_or_create_subscription(db)
    try:
        return create_stripe_billing_portal_session(
            customer_id=req.customer_id,
            customer_email=sub.billing_email,
            return_url=req.return_url,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.post("/webhooks/stripe")
async def stripe_billing_webhook(
    request: Request,
    stripe_signature: str = Header(default="", alias="Stripe-Signature"),
    db: Session = Depends(get_db),
) -> dict:
    """Stripe 官方订阅 Webhook 端点：HMAC-SHA256 验签并幂等更新工作区套餐状态与配额硬限流。"""
    raw_body = await request.body()
    try:
        verify_stripe_webhook_signature(raw_body, stripe_signature, settings.stripe_webhook_secret)
        event = json.loads(raw_body.decode("utf-8"))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Stripe Webhook JSON 解析失败") from exc

    return process_stripe_webhook_event(db, event)
