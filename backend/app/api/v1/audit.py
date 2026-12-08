"""Unified cross-module audit log aggregation endpoint (/api/v1/audit/logs)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import AuthUser, require_roles
from app.models.account import Account
from app.models.brand import BrandVersion
from app.models.case import CaseAdmissionAudit
from app.models.market import ApiSelfTestLog
from app.models.publish import PublishTask
from app.models.user import User

router = APIRouter(prefix="/audit", tags=["audit-logs"])


class AuditLogItem(BaseModel):
    id: str
    category: Literal["case", "brand", "publish", "selftest", "user"]
    action: str
    status: Literal["success", "warning", "error", "info"]
    target: str
    operator: str
    summary: str
    detail: dict = Field(default_factory=dict)
    created_at: datetime


class AuditLogsResponse(BaseModel):
    total: int
    counts_by_category: dict[str, int] = Field(default_factory=dict)
    items: list[AuditLogItem] = Field(default_factory=list)


def _as_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@router.get("/logs", response_model=AuditLogsResponse)
def list_audit_logs(
    category: Literal["all", "case", "brand", "publish", "selftest", "user"] = Query(default="all"),
    q: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=100, ge=1, le=300),
    _admin: AuthUser = require_roles("admin"),
    db: Session = Depends(get_db),
) -> AuditLogsResponse:
    """全站操作审计日志：聚合案例准入/编辑、品牌版本、发布/删帖、接口自检与成员管理记录。"""

    per_source_limit = min(120, max(limit, 60))
    accounts_map = {a.id: a.handle for a in db.scalars(select(Account)).all()}
    events: list[AuditLogItem] = []

    # 1. Case admission, edit, archive & review writeback audits
    case_audits = list(
        db.scalars(
            select(CaseAdmissionAudit)
            .order_by(CaseAdmissionAudit.created_at.desc())
            .limit(per_source_limit)
        ).all()
    )
    for ca in case_audits:
        st: Literal["success", "warning", "error", "info"] = (
            "success" if ca.cl1_passed else ("warning" if ca.action in {"OVERRIDE", "NEGATIVE"} else "error")
        )
        note = ca.override_reason or (f"动作 {ca.action}" + ("（机检通过）" if ca.cl1_passed else "（含未通过项）"))
        events.append(
            AuditLogItem(
                id=f"case:{ca.id}",
                category="case",
                action=ca.action,
                status=st,
                target=ca.case_id,
                operator=ca.operator or "system",
                summary=f"案例 {ca.case_id} · {note}",
                detail={
                    "case_id": ca.case_id,
                    "action": ca.action,
                    "cl1_passed": ca.cl1_passed,
                    "override_reason": ca.override_reason,
                },
                created_at=_as_utc(ca.created_at),
            )
        )

    # 2. Brand version snapshots & rollbacks
    brand_versions = list(
        db.scalars(
            select(BrandVersion)
            .order_by(BrandVersion.created_at.desc())
            .limit(per_source_limit)
        ).all()
    )
    for bv in brand_versions:
        events.append(
            AuditLogItem(
                id=f"brand:{bv.id}",
                category="brand",
                action="BRAND_VERSION",
                status="info",
                target=f"{bv.brand_id} (v{bv.version})",
                operator=bv.operator or "system",
                summary=f"品牌包 {bv.brand_id} 保存版本 v{bv.version}：{bv.change_note or '配置更新'}",
                detail={
                    "brand_id": bv.brand_id,
                    "version": bv.version,
                    "change_note": bv.change_note,
                },
                created_at=_as_utc(bv.created_at),
            )
        )

    # 3. Publish lifecycle events (published, failed, deleted, expired)
    pub_tasks = list(
        db.scalars(
            select(PublishTask)
            .where(PublishTask.status.in_(["PUBLISHED", "FAILED", "DELETED", "EXPIRED"]))
            .order_by(PublishTask.created_at.desc())
            .limit(per_source_limit)
        ).all()
    )
    for pt in pub_tasks:
        handle = accounts_map.get(pt.account_id or "", pt.account_id or "unknown")
        h_disp = handle if handle.startswith("@") else f"@{handle}"
        if pt.status == "PUBLISHED":
            st_pub: Literal["success", "warning", "error", "info"] = "success"
            summary = f"{h_disp} 成功发布帖子" + (f"（ID: {pt.threads_post_id}）" if pt.threads_post_id else "")
            ts = pt.published_at or pt.created_at
        elif pt.status == "DELETED":
            st_pub = "warning"
            summary = f"{h_disp} 删除已发帖子：{pt.deleted_reason or '人工删帖'}"
            ts = pt.deleted_at or pt.created_at
        elif pt.status == "EXPIRED":
            st_pub = "warning"
            summary = f"{h_disp} 排期任务过期未发布"
            ts = pt.created_at
        else:
            st_pub = "error"
            summary = f"{h_disp} 发布失败：{pt.error_message or '未知错误'}"
            ts = pt.created_at

        events.append(
            AuditLogItem(
                id=f"publish:{pt.id}",
                category="publish",
                action=f"PUBLISH_{pt.status}",
                status=st_pub,
                target=h_disp,
                operator="publisher",
                summary=summary,
                detail={
                    "task_id": pt.id,
                    "status": pt.status,
                    "threads_post_id": pt.threads_post_id,
                    "error_message": pt.error_message,
                    "deleted_reason": pt.deleted_reason,
                },
                created_at=_as_utc(ts),
            )
        )

    # 4. API self-test diagnostics
    selftests = list(
        db.scalars(
            select(ApiSelfTestLog)
            .order_by(ApiSelfTestLog.created_at.desc())
            .limit(per_source_limit)
        ).all()
    )
    for st_log in selftests:
        handle = accounts_map.get(st_log.account_id or "", st_log.account_id or "system")
        h_disp = handle if handle.startswith("@") or handle == "system" else f"@{handle}"
        events.append(
            AuditLogItem(
                id=f"selftest:{st_log.id}",
                category="selftest",
                action=st_log.test_type.upper(),
                status="success" if st_log.passed else "error",
                target=h_disp,
                operator="diagnostics",
                summary=f"接口诊断 [{st_log.test_type}]：{st_log.summary}",
                detail=dict(st_log.detail or {}),
                created_at=_as_utc(st_log.created_at),
            )
        )

    # 5. Team user accounts & recent logins
    users = list(db.scalars(select(User).order_by(User.created_at.desc()).limit(50)).all())
    for u in users:
        events.append(
            AuditLogItem(
                id=f"user-created:{u.id}",
                category="user",
                action="USER_CREATED",
                status="info",
                target=f"{u.username} ({u.role})",
                operator="admin",
                summary=f"成员账号 {u.display_name} (@{u.username}) 已创建，角色：{u.role}",
                detail={"username": u.username, "role": u.role, "is_active": u.is_active},
                created_at=_as_utc(u.created_at),
            )
        )
        if u.last_login_at is not None:
            events.append(
                AuditLogItem(
                    id=f"user-login:{u.id}",
                    category="user",
                    action="USER_LOGIN",
                    status="success",
                    target=f"{u.username} ({u.role})",
                    operator=u.username,
                    summary=f"成员 {u.display_name} (@{u.username}) 登录工作台",
                    detail={"username": u.username, "role": u.role},
                    created_at=_as_utc(u.last_login_at),
                )
            )

    events.sort(key=lambda e: e.created_at, reverse=True)

    counts: dict[str, int] = {"all": len(events), "case": 0, "brand": 0, "publish": 0, "selftest": 0, "user": 0}
    for e in events:
        counts[e.category] = counts.get(e.category, 0) + 1

    filtered = events
    if category != "all":
        filtered = [e for e in filtered if e.category == category]
    if q and q.strip():
        needle = q.strip().lower()
        filtered = [
            e
            for e in filtered
            if needle in e.summary.lower()
            or needle in e.target.lower()
            or needle in e.operator.lower()
            or needle in e.action.lower()
        ]

    return AuditLogsResponse(
        total=len(filtered),
        counts_by_category=counts,
        items=filtered[:limit],
    )
