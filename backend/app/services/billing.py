"""SaaS subscription catalog, real-time usage metering, and optional hard-quota enforcement."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import time
from typing import Literal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.tenancy import tenant_context
from app.models.account import Account
from app.models.billing import WorkspaceSubscription
from app.models.candidate import Candidate
from app.models.commercial import TenantLlmConfig
from app.models.jobs import AsyncJob, OutboxEvent
from app.models.market import ApiSelfTestLog
from app.models.memory_engage import PostComment
from app.models.publish import PublishTask
from app.models.tenancy import Membership
from app.models.user import User

# Commercial SaaS catalog (§2.11): Trial (14d), Pro, Business, Enterprise (+ legacy starter alias)
ALL_PLANS_CATALOG: dict[str, dict] = {
    "trial": {
        "plan_key": "trial",
        "name": "Trial 14天试用版",
        "tagline": "14 天免费体验完整内容生产、质检与排期发布闭环",
        "monthly_price_usd": 0,
        "yearly_price_usd": 0,
        "llm_generations_limit": 100,
        "accounts_limit": 1,
        "published_posts_limit": 30,
        "members_limit": 2,
        "features": [
            "1 个 Threads 账号与 1 个品牌包",
            "14 天内 100 次 AI 内容生成",
            "每月 30 篇定时排期与自动发布",
            "2 名团队协作成员",
        ],
    },
    "business": {
        "plan_key": "business",
        "name": "Business 商业增长版",
        "tagline": "面向多品牌运营与代理商团队，支持自定义审批流与 API 集成",
        "monthly_price_usd": 149,
        "yearly_price_usd": 119,
        "llm_generations_limit": 5000,
        "accounts_limit": 20,
        "published_posts_limit": 3000,
        "members_limit": 20,
        "features": [
            "最多接入 20 个 Threads 账号与 10 个品牌包",
            "每月 5,000 次 AI 内容生成与变体",
            "每月 3,000 篇定时发布与互动回复",
            "20 名成员 + 四眼审批 + API Key 自动化",
        ],
    },
}

PLAN_CATALOG: dict[str, dict] = {
    "starter": {
        "plan_key": "starter",
        "name": "Starter 入门版",
        "tagline": "适合单人或轻量试水，快速跑通内容生产与排期闭环",
        "monthly_price_usd": 0,
        "yearly_price_usd": 0,
        "llm_generations_limit": 150,
        "accounts_limit": 3,
        "published_posts_limit": 90,
        "members_limit": 3,
        "features": [
            "最多接入 3 个 Threads 账号",
            "每月 150 次 AI 内容与回复生成",
            "每月 90 篇定时排期与自动发布",
            "最多 3 名团队协作成员",
            "完整质检门禁 + 案例库准入",
        ],
    },
    "pro": {
        "plan_key": "pro",
        "name": "Pro 专业运营版",
        "tagline": "面向成长型增长团队，支持多账号矩阵、互动收件箱与数据复盘",
        "monthly_price_usd": 79,
        "yearly_price_usd": 63,
        "llm_generations_limit": 1500,
        "accounts_limit": 15,
        "published_posts_limit": 600,
        "members_limit": 15,
        "features": [
            "最多接入 15 个 Threads 账号（含时区泳道）",
            "每月 1,500 次 AI 多变体生成与评论起草",
            "每月 600 篇定时排期与自动发布",
            "最多 15 名成员 + RBAC 角色权限隔离",
            "D1/D3/D7 数据回流、元素复盘与全站审计日志",
        ],
    },
    "enterprise": {
        "plan_key": "enterprise",
        "name": "Enterprise 企业多品牌版",
        "tagline": "面向多品牌 / 多市场代理与规模化矩阵，支持自定义配额与专属部署",
        "monthly_price_usd": 249,
        "yearly_price_usd": 199,
        "llm_generations_limit": 10000,
        "accounts_limit": 100,
        "published_posts_limit": 5000,
        "members_limit": 100,
        "features": [
            "最多接入 100 个 Threads 账号与不限品牌/市场包",
            "每月 10,000 次 AI 生成额度（支持自定义扩容）",
            "每月 5,000 篇高并发排期发布与 429 熔断保护",
            "最多 100 名团队成员 + 完整操作审计",
            "支持自定义配额上限、私有模型与 OAuth 专属配置",
        ],
    },
}


def _as_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _lookup_plan(plan_key: str) -> dict:
    if plan_key in PLAN_CATALOG:
        return PLAN_CATALOG[plan_key]
    if plan_key in ALL_PLANS_CATALOG:
        return ALL_PLANS_CATALOG[plan_key]
    return PLAN_CATALOG["pro"]


def _is_valid_plan(plan_key: str) -> bool:
    return plan_key in PLAN_CATALOG or plan_key in ALL_PLANS_CATALOG


def get_or_create_subscription(db: Session) -> WorkspaceSubscription:
    sub = db.scalar(select(WorkspaceSubscription))
    if sub is None:
        now = datetime.now(timezone.utc)
        sub = WorkspaceSubscription(
            plan_key="pro",
            billing_cycle="monthly",
            status="ACTIVE",
            enforce_hard_limits=False,
            billing_email="billing@workspace.local",
            cycle_started_at=now.replace(day=1, hour=0, minute=0, second=0, microsecond=0),
            cycle_renews_at=(now.replace(day=1, hour=0, minute=0, second=0, microsecond=0) + timedelta(days=32)).replace(
                day=1
            ),
            updated_by="system",
        )
        db.add(sub)
        db.commit()
        db.refresh(sub)
    return sub


def _effective_limits(sub: WorkspaceSubscription) -> dict[str, int]:
    plan = _lookup_plan(sub.plan_key)
    return {
        "llm_generations": sub.custom_llm_quota if sub.custom_llm_quota is not None else plan["llm_generations_limit"],
        "accounts": sub.custom_accounts_limit if sub.custom_accounts_limit is not None else plan["accounts_limit"],
        "published_posts": sub.custom_publish_quota if sub.custom_publish_quota is not None else plan["published_posts_limit"],
        "members": sub.custom_members_limit if sub.custom_members_limit is not None else plan["members_limit"],
    }


def _meter_status(used: int, limit: int) -> Literal["ok", "warning", "exceeded"]:
    if limit <= 0:
        return "exceeded" if used > 0 else "ok"
    ratio = used / limit
    if ratio >= 1.0:
        return "exceeded"
    if ratio >= 0.8:
        return "warning"
    return "ok"


def _compute_live_usage(db: Session, now: datetime) -> dict[str, int]:
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    cand_month = (
        db.scalar(select(func.count(Candidate.id)).where(Candidate.created_at >= month_start)) or 0
    )
    reply_drafts_month = (
        db.scalar(
            select(func.count(PostComment.id)).where(
                PostComment.reply_draft.is_not(None),
                PostComment.created_at >= month_start,
            )
        )
        or 0
    )
    in_flight_reserved = (
        db.scalar(
            select(func.coalesce(func.sum(AsyncJob.quota_reserved), 0)).where(
                AsyncJob.status.in_(("QUEUED", "RUNNING", "RETRY_WAIT")),
                AsyncJob.created_at >= month_start,
            )
        )
        or 0
    )
    llm_used = int(cand_month) + int(reply_drafts_month) + int(in_flight_reserved)

    accounts_used = int(db.scalar(select(func.count(Account.id))) or 0)

    published_month = int(
        db.scalar(
            select(func.count(PublishTask.id)).where(
                PublishTask.status == "PUBLISHED",
                PublishTask.published_at.is_not(None),
                PublishTask.published_at >= month_start,
            )
        )
        or 0
    )
    scheduled_pending = int(
        db.scalar(select(func.count(PublishTask.id)).where(PublishTask.status == "SCHEDULED")) or 0
    )

    active_members = int(
        db.scalar(
            select(func.count(Membership.id)).where(Membership.status == "ACTIVE")
        )
        or 0
    )
    if active_members > 0:
        members_used = active_members
    else:
        active_users = int(db.scalar(select(func.count(User.id)).where(User.is_active.is_(True))) or 0)
        members_used = max(1, active_users)

    return {
        "llm_generations": llm_used,
        "accounts": accounts_used,
        "published_posts": published_month,
        "scheduled_pending": scheduled_pending,
        "members": members_used,
    }


def enforce_workspace_quota(
    db: Session,
    metric: Literal["llm_generations", "accounts", "published_posts", "members"],
    increment: int = 1,
) -> None:
    """When enforce_hard_limits=True on the workspace subscription, reject operations exceeding plan quota with HTTP 402.

    Enterprise BYOK tenants bypass platform `llm_generations` quota checks (§2.9).
    """
    if metric == "llm_generations":
        tid = db.info.get("tenant_id")
        if tid:
            llm_cfg = db.scalar(
                select(TenantLlmConfig)
                .where(
                    TenantLlmConfig.tenant_id == tid,
                    TenantLlmConfig.use_byok.is_(True),
                    TenantLlmConfig.is_active.is_(True),
                )
                .execution_options(skip_tenant_filter=True)
            )
            if llm_cfg is not None and (llm_cfg.api_key_encrypted or "").strip():
                return

    sub = get_or_create_subscription(db)
    if not sub.enforce_hard_limits:
        return

    limits = _effective_limits(sub)
    usage = _compute_live_usage(db, datetime.now(timezone.utc))
    used = usage[metric]
    limit = limits[metric]
    if used + increment > limit:
        labels = {
            "llm_generations": "本月 LLM 生成额度",
            "accounts": "可接入 Threads 账号数量上限",
            "published_posts": "本月发帖配额",
            "members": "团队成员席位上限",
        }
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=f"已达到当前套餐「{_lookup_plan(sub.plan_key).get('name', sub.plan_key)}」的{labels[metric]}（{used}/{limit}），请前往「套餐与用量」升级套餐或调整配额。",
        )


def get_billing_summary(db: Session) -> dict:
    """Return full SaaS billing dashboard payload: plan, live meters, 14-day usage breakdown, and catalog."""
    now = datetime.now(timezone.utc)
    sub = get_or_create_subscription(db)
    plan = _lookup_plan(sub.plan_key)
    limits = _effective_limits(sub)
    usage = _compute_live_usage(db, now)

    def _meter(key: str, label: str, unit: str) -> dict:
        u = usage[key]
        lim = limits[key]
        pct = min(100, round((u / max(1, lim)) * 100)) if lim > 0 else 100
        return {
            "key": key,
            "label": label,
            "unit": unit,
            "used": u,
            "limit": lim,
            "percent": pct,
            "status": _meter_status(u, lim),
        }

    meters = [
        _meter("llm_generations", "本月 LLM 生成额度", "次"),
        _meter("accounts", "Threads 账号席位", "个"),
        _meter("published_posts", "本月已发帖用量", "篇"),
        _meter("members", "团队协作席位", "人"),
    ]

    # 14-day daily usage breakdown
    days = 14
    today_utc = now.date()
    start_date = today_utc - timedelta(days=days - 1)
    start_dt = datetime(start_date.year, start_date.month, start_date.day, tzinfo=timezone.utc)

    buckets: dict[str, dict] = {}
    for offset in range(days):
        d_str = (start_date + timedelta(days=offset)).isoformat()
        buckets[d_str] = {"date": d_str, "llm_generations": 0, "published_posts": 0}

    recent_cands = list(
        db.scalars(select(Candidate).where(Candidate.created_at >= start_dt)).all()
    )
    for c in recent_cands:
        d_str = _as_utc(c.created_at).date().isoformat()
        if d_str in buckets:
            buckets[d_str]["llm_generations"] += 1

    recent_draft_comments = list(
        db.scalars(
            select(PostComment).where(
                PostComment.reply_draft.is_not(None),
                PostComment.created_at >= start_dt,
            )
        ).all()
    )
    for cm in recent_draft_comments:
        d_str = _as_utc(cm.created_at).date().isoformat()
        if d_str in buckets:
            buckets[d_str]["llm_generations"] += 1

    recent_pubs = list(
        db.scalars(
            select(PublishTask).where(
                PublishTask.status == "PUBLISHED",
                PublishTask.published_at.is_not(None),
                PublishTask.published_at >= start_dt,
            )
        ).all()
    )
    for pt in recent_pubs:
        d_str = _as_utc(pt.published_at).date().isoformat()
        if d_str in buckets:
            buckets[d_str]["published_posts"] += 1

    price_usd = plan["yearly_price_usd"] if sub.billing_cycle == "yearly" else plan["monthly_price_usd"]
    # Rough token & cost estimate (~1,800 tokens/generation, ~$0.0005/gen on DeepSeek)
    estimated_tokens = usage["llm_generations"] * 1800
    estimated_llm_cost_usd = round(usage["llm_generations"] * 0.0005, 4)

    return {
        "subscription": {
            "id": sub.id,
            "plan_key": sub.plan_key,
            "plan_name": plan["name"],
            "billing_cycle": sub.billing_cycle,
            "status": sub.status,
            "price_usd_per_month": price_usd,
            "enforce_hard_limits": sub.enforce_hard_limits,
            "custom_llm_quota": sub.custom_llm_quota,
            "custom_accounts_limit": sub.custom_accounts_limit,
            "custom_publish_quota": sub.custom_publish_quota,
            "custom_members_limit": sub.custom_members_limit,
            "billing_email": sub.billing_email,
            "cycle_started_at": _as_utc(sub.cycle_started_at),
            "cycle_renews_at": _as_utc(sub.cycle_renews_at),
            "updated_by": sub.updated_by,
            "updated_at": _as_utc(sub.updated_at),
        },
        "meters": meters,
        "scheduled_pending_count": usage["scheduled_pending"],
        "llm_runtime": {
            "provider": settings.llm_provider,
            "model": settings.llm_model,
            "estimated_tokens_month": estimated_tokens,
            "estimated_llm_cost_usd": estimated_llm_cost_usd,
        },
        "daily_usage": list(buckets.values()),
        "plans": list(PLAN_CATALOG.values()),
    }


def update_subscription(
    db: Session,
    *,
    operator: str,
    plan_key: str | None = None,
    billing_cycle: str | None = None,
    enforce_hard_limits: bool | None = None,
    billing_email: str | None = None,
    custom_llm_quota: int | None = None,
    custom_accounts_limit: int | None = None,
    custom_publish_quota: int | None = None,
    custom_members_limit: int | None = None,
    clear_custom_overrides: bool = False,
) -> dict:
    sub = get_or_create_subscription(db)
    old_plan = sub.plan_key

    if plan_key is not None:
        if not _is_valid_plan(plan_key):
            raise ValueError(f"未知套餐类型：{plan_key}")
        sub.plan_key = plan_key
    if billing_cycle is not None:
        if billing_cycle not in {"monthly", "yearly"}:
            raise ValueError("计费周期仅支持 monthly 或 yearly")
        sub.billing_cycle = billing_cycle
    if enforce_hard_limits is not None:
        sub.enforce_hard_limits = enforce_hard_limits
    if billing_email is not None and billing_email.strip():
        sub.billing_email = billing_email.strip()

    if clear_custom_overrides:
        sub.custom_llm_quota = None
        sub.custom_accounts_limit = None
        sub.custom_publish_quota = None
        sub.custom_members_limit = None
    else:
        if custom_llm_quota is not None:
            sub.custom_llm_quota = custom_llm_quota
        if custom_accounts_limit is not None:
            sub.custom_accounts_limit = custom_accounts_limit
        if custom_publish_quota is not None:
            sub.custom_publish_quota = custom_publish_quota
        if custom_members_limit is not None:
            sub.custom_members_limit = custom_members_limit

    sub.updated_by = operator
    sub.updated_at = datetime.now(timezone.utc)

    db.add(
        ApiSelfTestLog(
            account_id=None,
            test_type="billing_change",
            passed=True,
            summary=f"套餐配置更新：{old_plan} → {sub.plan_key}（周期：{sub.billing_cycle}，硬限流：{'开启' if sub.enforce_hard_limits else '关闭'}，操作人：{operator}）",
            detail={
                "old_plan": old_plan,
                "new_plan": sub.plan_key,
                "billing_cycle": sub.billing_cycle,
                "enforce_hard_limits": sub.enforce_hard_limits,
                "operator": operator,
            },
        )
    )
    db.commit()
    db.refresh(sub)
    return get_billing_summary(db)


def verify_stripe_webhook_signature(raw_body: bytes, sig_header: str, webhook_secret: str, *, tolerance_seconds: int = 300) -> None:
    """Verify official Stripe-Signature header (`t=<ts>,v1=<hex_hmac_sha256>`) in constant time."""
    if not webhook_secret.strip():
        raise ValueError("未配置 STRIPE_WEBHOOK_SECRET，无法校验 Stripe Webhook 签名")
    if not sig_header:
        raise ValueError("缺少 Stripe-Signature 请求头")

    timestamp_str = ""
    signatures: list[str] = []
    for part in sig_header.split(","):
        k, _, v = part.strip().partition("=")
        if k == "t":
            timestamp_str = v
        elif k == "v1" and v:
            signatures.append(v)

    if not timestamp_str or not signatures:
        raise ValueError("Stripe-Signature 格式无效")
    try:
        ts = int(timestamp_str)
    except ValueError as exc:
        raise ValueError("Stripe-Signature 时间戳无效") from exc

    if abs(int(time.time()) - ts) > tolerance_seconds:
        raise ValueError("Stripe Webhook 时间戳已过期（防重放拦截）")

    signed_payload = f"{timestamp_str}.".encode("utf-8") + raw_body
    expected = hmac.new(webhook_secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, s) for s in signatures):
        raise ValueError("Stripe Webhook 签名校验失败")


def process_stripe_webhook_event(db: Session, event: dict) -> dict:
    """Apply Stripe subscription lifecycle event idempotently to target WorkspaceSubscription."""
    event_type = str(event.get("type") or "")
    obj = (event.get("data") or {}).get("object") or {}
    metadata = obj.get("metadata") or {}
    tenant_id = str(metadata.get("tenant_id") or "").strip()
    workspace_id = str(metadata.get("workspace_id") or "").strip()
    plan_key = str(metadata.get("plan_key") or "").strip().lower()

    if not tenant_id or not workspace_id:
        return {"handled": False, "reason": "missing tenant_id/workspace_id metadata", "event_type": event_type}

    with tenant_context(db, tenant_id=tenant_id, workspace_id=workspace_id):
        sub = get_or_create_subscription(db)
        old_plan = sub.plan_key
        old_status = sub.status

        if event_type in {"checkout.session.completed", "customer.subscription.updated"}:
            if plan_key and _is_valid_plan(plan_key):
                sub.plan_key = plan_key
            stripe_status = str(obj.get("status") or "active").lower()
            if stripe_status in {"active", "complete", "paid"}:
                sub.status = "ACTIVE"
            elif stripe_status == "trialing":
                sub.status = "TRIAL"
            elif stripe_status in {"past_due", "unpaid"}:
                sub.status = "PAST_DUE"
            sub.enforce_hard_limits = True
            sub.updated_by = "stripe-webhook"
        elif event_type == "invoice.payment_failed":
            sub.status = "PAST_DUE"
            sub.updated_by = "stripe-webhook"
        elif event_type == "customer.subscription.deleted":
            sub.status = "CANCELED"
            sub.plan_key = "starter"
            sub.enforce_hard_limits = True
            sub.updated_by = "stripe-webhook"
        else:
            return {"handled": False, "event_type": event_type}

        db.add(
            OutboxEvent(
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                event_type=f"billing.{event_type}",
                aggregate_type="workspace_subscription",
                aggregate_id=sub.id,
                payload={
                    "old_plan": old_plan,
                    "new_plan": sub.plan_key,
                    "old_status": old_status,
                    "new_status": sub.status,
                },
            )
        )
        db.commit()
        return {
            "handled": True,
            "event_type": event_type,
            "workspace_id": workspace_id,
            "plan_key": sub.plan_key,
            "status": sub.status,
        }
