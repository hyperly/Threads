"""Platform Operations Console API (§2.12): isolated admin authentication, IP allowlist, kill switch,
feature flags, tenant metadata, queue health, support access grants, and Prometheus metrics."""

from __future__ import annotations

import hmac
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.observability import metrics_collector
from app.core.security import AuthUser
from app.core.tenancy import tenant_context
from app.models.account import Account
from app.models.billing import WorkspaceSubscription
from app.models.commercial import UsageRecord
from app.models.jobs import AsyncJob, OutboxEvent
from app.models.platform import SupportAccessGrant
from app.models.publish import PublishTask
from app.models.tenancy import Organization, Workspace
from app.services.audit_service import record_audit_event
from app.services.platform_ops import (
    get_feature_flags,
    get_global_publish_kill_switch,
    set_feature_flags,
    set_global_publish_kill_switch,
)

router = APIRouter(prefix="/platform", tags=["platform-ops"])


def require_platform_admin(
    request: Request,
    admin_key: str = Header(default="", alias="X-Platform-Admin-Key"),
    staff_email: str = Header(default="platform-admin@internal", alias="X-Platform-Staff-Email"),
) -> str:
    """Authenticate internal platform operators with dedicated secret + optional IP allowlist."""
    expected = (settings.platform_admin_secret or "").strip()
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="平台运营后台未配置 PLATFORM_ADMIN_SECRET，接口已默认关闭",
        )
    if not admin_key or not hmac.compare_digest(admin_key.strip(), expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="平台管理员凭证无效",
        )

    allowed_ips_raw = (settings.platform_admin_allowed_ips or "").strip()
    if allowed_ips_raw:
        allowed_set = {ip.strip() for ip in allowed_ips_raw.split(",") if ip.strip()}
        client_ip = request.client.host if request.client else ""
        if client_ip not in allowed_set:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"来源 IP ({client_ip}) 不在平台运营后台白名单中",
            )
    return staff_email.strip() or "platform-admin@internal"


class KillSwitchUpdateRequest(BaseModel):
    enabled: bool
    reason: str = Field(default="", max_length=300)


class TenantStatusUpdateRequest(BaseModel):
    status: Literal["ACTIVE", "SUSPENDED"]
    reason: str = Field(default="", max_length=300)


class FeatureFlagsUpdateRequest(BaseModel):
    flags: dict[str, bool]


@router.get("/overview")
def get_platform_overview(
    _staff: str = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> dict:
    """平台运营总览：仅返回聚合元数据、队列健康、LLM 消耗与全局急停状态（绝不泄露租户私密内容）。"""
    org_count = int(db.scalar(select(func.count(Organization.id))) or 0)
    ws_count = int(db.scalar(select(func.count(Workspace.id)).execution_options(skip_tenant_filter=True)) or 0)
    acct_count = int(db.scalar(select(func.count(Account.id)).execution_options(skip_tenant_filter=True)) or 0)

    job_rows = db.execute(
        select(AsyncJob.status, func.count(AsyncJob.id))
        .group_by(AsyncJob.status)
        .execution_options(skip_tenant_filter=True)
    ).all()
    jobs_by_status = {str(st): int(cnt) for st, cnt in job_rows}

    outbox_pending = int(
        db.scalar(
            select(func.count(OutboxEvent.id))
            .where(OutboxEvent.status == "PENDING")
            .execution_options(skip_tenant_filter=True)
        )
        or 0
    )
    total_tokens = int(
        db.scalar(select(func.coalesce(func.sum(UsageRecord.total_tokens), 0)).execution_options(skip_tenant_filter=True))
        or 0
    )
    total_usd = float(
        db.scalar(
            select(func.coalesce(func.sum(UsageRecord.estimated_cost_usd), 0.0)).execution_options(
                skip_tenant_filter=True
            )
        )
        or 0.0
    )

    return {
        "organizations_count": org_count,
        "workspaces_count": ws_count,
        "connected_accounts_count": acct_count,
        "jobs_by_status": jobs_by_status,
        "outbox_pending_count": outbox_pending,
        "total_llm_tokens": total_tokens,
        "total_llm_cost_usd": round(total_usd, 6),
        "kill_switch": get_global_publish_kill_switch(db),
        "feature_flags": get_feature_flags(db),
    }


@router.get("/tenants")
def list_platform_tenants_metadata(
    _staff: str = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> list[dict]:
    """查询全部租户元数据清单（零私密正文、零 OAuth 令牌）。"""
    orgs = list(db.scalars(select(Organization).order_by(Organization.created_at.desc())).all())
    result: list[dict] = []
    for org in orgs:
        ws_cnt = int(
            db.scalar(
                select(func.count(Workspace.id))
                .where(Workspace.tenant_id == org.id)
                .execution_options(skip_tenant_filter=True)
            )
            or 0
        )
        acc_cnt = int(
            db.scalar(
                select(func.count(Account.id))
                .where(Account.tenant_id == org.id)
                .execution_options(skip_tenant_filter=True)
            )
            or 0
        )
        sub = db.scalar(
            select(WorkspaceSubscription)
            .where(WorkspaceSubscription.tenant_id == org.id)
            .execution_options(skip_tenant_filter=True)
        )
        result.append(
            {
                "id": org.id,
                "name": org.name,
                "slug": org.slug,
                "status": org.status,
                "dry_run_mode": org.dry_run_mode,
                "workspaces_count": ws_cnt,
                "accounts_count": acc_cnt,
                "plan_key": sub.plan_key if sub else "none",
                "subscription_status": sub.status if sub else "NONE",
                "created_at": org.created_at.isoformat() if org.created_at else None,
            }
        )
    return result


@router.patch("/tenants/{tenant_id}/status")
def update_tenant_lifecycle_status(
    tenant_id: str,
    req: TenantStatusUpdateRequest,
    _staff: str = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> dict:
    """平台管理员启停租户（ACTIVE / SUSPENDED）。"""
    org = db.get(Organization, tenant_id)
    if org is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant organization not found")
    org.status = req.status
    db.commit()
    return {"tenant_id": org.id, "status": org.status, "reason": req.reason}


@router.get("/kill-switch")
def get_kill_switch_endpoint(
    _staff: str = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> dict:
    return get_global_publish_kill_switch(db)


@router.put("/kill-switch")
def update_kill_switch_endpoint(
    req: KillSwitchUpdateRequest,
    staff: str = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> dict:
    """全局发布急停开关：开启后全平台立即阻断所有发布任务执行与调度入队。"""
    return set_global_publish_kill_switch(db, enabled=req.enabled, reason=req.reason, updated_by=staff)


@router.get("/feature-flags")
def get_feature_flags_endpoint(
    _staff: str = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> dict:
    return {"flags": get_feature_flags(db)}


@router.put("/feature-flags")
def update_feature_flags_endpoint(
    req: FeatureFlagsUpdateRequest,
    staff: str = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> dict:
    return {"flags": set_feature_flags(db, flags=req.flags, updated_by=staff)}


@router.get("/jobs/health")
def get_jobs_queue_health(
    limit: int = Query(default=20, ge=1, le=100),
    _staff: str = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> dict:
    """查看全局异步任务队列积压、失败率与最近失败任务元数据（用于平台客服排查与重试）。"""
    rows = db.execute(
        select(AsyncJob.status, func.count(AsyncJob.id))
        .group_by(AsyncJob.status)
        .execution_options(skip_tenant_filter=True)
    ).all()
    counts = {str(st): int(cnt) for st, cnt in rows}
    recent_failed = list(
        db.scalars(
            select(AsyncJob)
            .where(AsyncJob.status == "FAILED")
            .order_by(AsyncJob.updated_at.desc())
            .limit(limit)
            .execution_options(skip_tenant_filter=True)
        ).all()
    )
    return {
        "counts": counts,
        "recent_failed": [
            {
                "id": j.id,
                "tenant_id": j.tenant_id,
                "workspace_id": j.workspace_id,
                "job_type": j.job_type,
                "attempts": j.attempts,
                "error_message": j.error_message,
                "updated_at": j.updated_at.isoformat() if j.updated_at else None,
            }
            for j in recent_failed
        ],
    }


@router.post("/jobs/{job_id}/retry")
def retry_failed_job_endpoint(
    job_id: str,
    _staff: str = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> dict:
    """平台客服重试失败的异步任务。"""
    job = db.scalar(
        select(AsyncJob)
        .where(AsyncJob.id == job_id)
        .execution_options(skip_tenant_filter=True)
    )
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    prev_guard = db.info.get("skip_tenant_write_guard", False)
    db.info["skip_tenant_write_guard"] = True
    try:
        job.status = "QUEUED"
        job.stage = "queued"
        job.progress = 0
        job.error_message = None
        job.locked_by = None
        job.locked_at = None
        job.run_after = datetime.now(timezone.utc)
        db.commit()
    finally:
        db.info["skip_tenant_write_guard"] = prev_guard
    return {"retried": True, "job_id": job.id, "status": job.status}


@router.get("/tenants/{tenant_id}/support-access")
def verify_platform_support_access(
    tenant_id: str,
    request: Request,
    staff_email: str = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> dict:
    """§2.5.4 #6: 平台客服默认无权访问租户业务数据，必须持有该租户管理员授予的有效限时授权（并在租户审计日志双向留痕）。"""
    now = datetime.now(timezone.utc)
    grants = list(
        db.scalars(
            select(SupportAccessGrant)
            .where(
                SupportAccessGrant.tenant_id == tenant_id,
                SupportAccessGrant.support_staff_email == staff_email.lower(),
                SupportAccessGrant.revoked_at.is_(None),
            )
            .order_by(SupportAccessGrant.expires_at.desc())
            .execution_options(skip_tenant_filter=True)
        ).all()
    )
    active_grant = None
    for g in grants:
        exp = g.expires_at if g.expires_at.tzinfo else g.expires_at.replace(tzinfo=timezone.utc)
        if exp > now:
            active_grant = g
            break

    if active_grant is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="访问被拒绝：您未获得该租户管理员授予的有效限时客服访问权限（默认 24 小时）",
        )

    # Record platform staff access into the tenant's immutable audit_logs so the tenant sees every visit
    with tenant_context(db, tenant_id=active_grant.tenant_id, workspace_id=active_grant.workspace_id):
        staff_actor = AuthUser(
            id=f"platform:{staff_email.lower()}",
            username=staff_email.lower(),
            display_name=f"Platform Support ({staff_email})",
            role="reviewer",
            tenant_id=active_grant.tenant_id,
            workspace_id=active_grant.workspace_id,
        )
        row = record_audit_event(
            db,
            actor=staff_actor,
            action="platform.support_access",
            resource_type="support_access_grant",
            resource_id=active_grant.id,
            summary=f"平台客服 {staff_email} 使用限时授权访问工作区（原因：{active_grant.reason}）",
            request=request,
        )
        row.actor_type = "platform_staff"
        db.commit()

    return {
        "granted": True,
        "grant_id": active_grant.id,
        "tenant_id": active_grant.tenant_id,
        "workspace_id": active_grant.workspace_id,
        "expires_at": active_grant.expires_at.isoformat(),
        "impersonation_banner": f"平台客服代操作模式（{staff_email} · 授权至 {active_grant.expires_at.isoformat()} · 全程已审计）",
    }


@router.get("/metrics", response_class=PlainTextResponse)
def export_prometheus_metrics(
    _staff: str = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> PlainTextResponse:
    """Prometheus 指标采集端点（HTTP 延迟/计数、队列积压、发布成功/失败计数、LLM Token 与费用）。"""
    queued = int(
        db.scalar(
            select(func.count(AsyncJob.id))
            .where(AsyncJob.status.in_(("QUEUED", "RETRY_WAIT")))
            .execution_options(skip_tenant_filter=True)
        )
        or 0
    )
    pub_ok = int(
        db.scalar(
            select(func.count(PublishTask.id))
            .where(PublishTask.status == "PUBLISHED")
            .execution_options(skip_tenant_filter=True)
        )
        or 0
    )
    pub_fail = int(
        db.scalar(
            select(func.count(PublishTask.id))
            .where(PublishTask.status == "FAILED")
            .execution_options(skip_tenant_filter=True)
        )
        or 0
    )
    llm_tokens = int(
        db.scalar(select(func.coalesce(func.sum(UsageRecord.total_tokens), 0)).execution_options(skip_tenant_filter=True))
        or 0
    )
    llm_cost = float(
        db.scalar(
            select(func.coalesce(func.sum(UsageRecord.estimated_cost_usd), 0.0)).execution_options(
                skip_tenant_filter=True
            )
        )
        or 0.0
    )
    kill_on = 1 if get_global_publish_kill_switch(db)["enabled"] else 0

    body = metrics_collector.render_prometheus(
        extra_gauges={
            "threads_jobs_queued": queued,
            "threads_publish_succeeded_total": pub_ok,
            "threads_publish_failed_total": pub_fail,
            "threads_llm_tokens_total": llm_tokens,
            "threads_llm_cost_usd_total": round(llm_cost, 6),
            "threads_global_kill_switch_enabled": kill_on,
        }
    )
    return PlainTextResponse(content=body, media_type="text/plain; version=0.0.4; charset=utf-8")
