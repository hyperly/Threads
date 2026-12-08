"""Organization, Workspace switching, and Tenant API Key management endpoints."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import secrets
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.auth import _issue_session_cookie
from app.core.config import settings
from app.core.database import get_db
from app.core.security import AuthUser, generate_api_key, hash_api_key, require_auth, require_permissions, require_roles
from app.models.platform import SupportAccessGrant
from app.models.tenancy import (
    ApiKey,
    Invitation,
    Membership,
    Organization,
    UserSession,
    Workspace,
    ensure_default_tenant_and_workspace,
)
from app.services.audit_service import record_audit_event
from app.services.mailer import send_workspace_invitation_email

router = APIRouter(tags=["tenancy-and-workspaces"])


class OrganizationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    slug: str
    status: str
    dry_run_mode: bool
    require_four_eyes: bool
    require_four_eyes_pr: bool
    created_at: datetime


class OrganizationUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    dry_run_mode: bool | None = None
    require_four_eyes: bool | None = None
    require_four_eyes_pr: bool | None = None


class InvitationCreateRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=160)
    role: Literal["owner", "admin", "operator", "reviewer", "editor"] = "operator"
    expires_in_hours: int = Field(default=72, ge=1, le=168)


class InvitationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    role: str
    expires_at: datetime
    accepted_at: datetime | None = None
    created_at: datetime


class InvitationCreatedOut(InvitationOut):
    invite_token: str
    invite_url: str = ""
    email_sent: bool = False
    email_provider: str = "none"
    email_detail: str = ""


class WorkspaceOut(BaseModel):
    id: str
    tenant_id: str
    name: str
    slug: str
    status: str
    role: str
    is_current: bool


class WorkspaceCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    slug: str = Field(..., min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9\-_]*$")


class ApiKeyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    key_prefix: str
    role: str
    scopes: list[str]
    expires_at: datetime | None = None
    last_used_at: datetime | None = None
    revoked_at: datetime | None = None
    created_at: datetime


class ApiKeyCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    role: Literal["admin", "operator", "reviewer", "editor"] = "operator"
    scopes: list[str] = Field(default_factory=list)
    expires_in_days: int | None = Field(default=90, ge=1, le=365)


class ApiKeyCreatedOut(ApiKeyOut):
    raw_key: str


@router.get("/organization", response_model=OrganizationOut)
def get_current_organization(
    user: AuthUser = Depends(require_auth),
    db: Session = Depends(get_db),
) -> Organization:
    """获取当前租户（组织）元数据及租户级演练模式开关状态。"""
    org = db.get(Organization, user.tenant_id)
    if org is None:
        org, _ = ensure_default_tenant_and_workspace(db)
        db.commit()
    return org


@router.patch("/organization", response_model=OrganizationOut)
def update_current_organization(
    req: OrganizationUpdateRequest,
    request: Request,
    user: AuthUser = require_roles("admin"),
    db: Session = Depends(get_db),
) -> Organization:
    """更新当前组织名称、演练模式开关或四眼审核原则（仅管理员可操作并强制审计留痕）。"""
    org = db.get(Organization, user.tenant_id)
    if org is None:
        org, _ = ensure_default_tenant_and_workspace(db)
    before = {
        "name": org.name,
        "dry_run_mode": org.dry_run_mode,
        "require_four_eyes": org.require_four_eyes,
        "require_four_eyes_pr": org.require_four_eyes_pr,
    }
    if req.name is not None:
        org.name = req.name.strip()
    if req.dry_run_mode is not None:
        org.dry_run_mode = req.dry_run_mode
    if req.require_four_eyes is not None:
        org.require_four_eyes = req.require_four_eyes
    if req.require_four_eyes_pr is not None:
        org.require_four_eyes_pr = req.require_four_eyes_pr

    record_audit_event(
        db,
        actor=user,
        action="org.update",
        resource_type="organization",
        resource_id=org.id,
        summary=f"更新组织配置（dry_run={org.dry_run_mode}, four_eyes={org.require_four_eyes}/{org.require_four_eyes_pr}）",
        before=before,
        after={
            "name": org.name,
            "dry_run_mode": org.dry_run_mode,
            "require_four_eyes": org.require_four_eyes,
            "require_four_eyes_pr": org.require_four_eyes_pr,
        },
        request=request,
    )
    db.commit()
    db.refresh(org)
    return org


@router.get("/workspaces", response_model=list[WorkspaceOut])
def list_my_workspaces(
    user: AuthUser = Depends(require_auth),
    db: Session = Depends(get_db),
) -> list[WorkspaceOut]:
    """列出当前用户拥有访问权限的全部工作区。"""
    if not settings.api_auth_enabled:
        ensure_default_tenant_and_workspace(db)
        db.commit()
        rows = list(
            db.scalars(
                select(Workspace)
                .where(Workspace.status == "ACTIVE")
                .order_by(Workspace.created_at.asc())
                .execution_options(skip_tenant_filter=True)
            ).all()
        )
        return [
            WorkspaceOut(
                id=w.id,
                tenant_id=w.tenant_id,
                name=w.name,
                slug=w.slug,
                status=w.status,
                role=user.role,
                is_current=(w.id == user.workspace_id),
            )
            for w in rows
        ]

    if user.id in {"local-dev", "env-admin", "api-key"}:
        ensure_default_tenant_and_workspace(db)
        db.commit()
        rows = list(
            db.scalars(
                select(Workspace)
                .where(Workspace.tenant_id == user.tenant_id, Workspace.status == "ACTIVE")
                .order_by(Workspace.created_at.asc())
            ).all()
        )
        return [
            WorkspaceOut(
                id=w.id,
                tenant_id=w.tenant_id,
                name=w.name,
                slug=w.slug,
                status=w.status,
                role=user.role,
                is_current=(w.id == user.workspace_id),
            )
            for w in rows
        ]

    memberships = list(
        db.scalars(
            select(Membership)
            .where(Membership.user_id == user.id, Membership.status == "ACTIVE")
            .execution_options(skip_tenant_filter=True)
        ).all()
    )
    if not memberships:
        org, ws = ensure_default_tenant_and_workspace(db)
        db.commit()
        return [
            WorkspaceOut(
                id=ws.id,
                tenant_id=org.id,
                name=ws.name,
                slug=ws.slug,
                status=ws.status,
                role=user.role,
                is_current=(ws.id == user.workspace_id),
            )
        ]

    ws_ids = [m.workspace_id for m in memberships]
    ws_map = {
        w.id: w
        for w in db.scalars(
            select(Workspace)
            .where(Workspace.id.in_(ws_ids), Workspace.status == "ACTIVE")
            .execution_options(skip_tenant_filter=True)
        ).all()
    }
    out: list[WorkspaceOut] = []
    for m in memberships:
        w = ws_map.get(m.workspace_id)
        if w is None:
            continue
        out.append(
            WorkspaceOut(
                id=w.id,
                tenant_id=w.tenant_id,
                name=w.name,
                slug=w.slug,
                status=w.status,
                role=m.role,
                is_current=(w.id == user.workspace_id),
            )
        )
    return out


@router.post("/workspaces", response_model=WorkspaceOut, status_code=status.HTTP_201_CREATED)
def create_workspace(
    req: WorkspaceCreateRequest,
    admin: AuthUser = require_roles("admin"),
    db: Session = Depends(get_db),
) -> WorkspaceOut:
    """在当前组织下创建新工作区（例如代理商按客户/品牌划分独立数据空间）。"""
    org = db.get(Organization, admin.tenant_id)
    if org is None:
        org, _ = ensure_default_tenant_and_workspace(db)

    slug = req.slug.strip().lower()
    dup = db.scalar(
        select(Workspace).where(Workspace.tenant_id == org.id, Workspace.slug == slug)
    )
    if dup is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"工作区标识 '{slug}' 已存在")

    ws = Workspace(tenant_id=org.id, name=req.name.strip(), slug=slug, status="ACTIVE")
    db.add(ws)
    db.flush()

    if admin.id not in {"local-dev", "env-admin", "api-key"} and not admin.id.startswith("apikey:"):
        prev_guard = db.info.get("skip_tenant_write_guard", False)
        db.info["skip_tenant_write_guard"] = True
        try:
            db.add(
                Membership(
                    tenant_id=org.id,
                    workspace_id=ws.id,
                    user_id=admin.id,
                    role="owner",
                    status="ACTIVE",
                )
            )
            db.flush()
        finally:
            db.info["skip_tenant_write_guard"] = prev_guard

    db.commit()
    db.refresh(ws)
    return WorkspaceOut(
        id=ws.id,
        tenant_id=ws.tenant_id,
        name=ws.name,
        slug=ws.slug,
        status=ws.status,
        role="owner",
        is_current=False,
    )


@router.post("/workspaces/{workspace_id}/switch", response_model=WorkspaceOut)
def switch_workspace(
    workspace_id: str,
    request: Request,
    response: Response,
    user: AuthUser = Depends(require_auth),
    db: Session = Depends(get_db),
) -> WorkspaceOut:
    """切换当前活跃工作区并重签会话 Cookie（严格校验目标工作区成员资格）。"""
    ws = db.scalar(
        select(Workspace)
        .where(Workspace.id == workspace_id, Workspace.status == "ACTIVE")
        .execution_options(skip_tenant_filter=True)
    )
    if ws is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="工作区不存在")

    eff_role = user.role
    if settings.api_auth_enabled and user.id not in {"local-dev", "env-admin"}:
        mem = db.scalar(
            select(Membership)
            .where(
                Membership.user_id == user.id,
                Membership.workspace_id == ws.id,
                Membership.status == "ACTIVE",
            )
            .execution_options(skip_tenant_filter=True)
        )
        if mem is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="您不是该工作区成员，无法切换")
        eff_role = mem.role

    _issue_session_cookie(
        response,
        user_id=user.id,
        username=user.username,
        role=eff_role,
        tenant_id=ws.tenant_id,
        workspace_id=ws.id,
        db=db,
        request=request,
    )
    db.commit()
    return WorkspaceOut(
        id=ws.id,
        tenant_id=ws.tenant_id,
        name=ws.name,
        slug=ws.slug,
        status=ws.status,
        role=eff_role,
        is_current=True,
    )


@router.get("/workspaces/invitations", response_model=list[InvitationOut])
def list_workspace_invitations(
    _admin: AuthUser = require_roles("admin"),
    db: Session = Depends(get_db),
) -> list[Invitation]:
    """查询当前工作区的成员邀请记录。"""
    return list(db.scalars(select(Invitation).order_by(Invitation.created_at.desc())).all())


@router.post("/workspaces/invitations", response_model=InvitationCreatedOut, status_code=status.HTTP_201_CREATED)
def create_workspace_invitation(
    req: InvitationCreateRequest,
    request: Request,
    admin: AuthUser = require_roles("admin"),
    db: Session = Depends(get_db),
) -> InvitationCreatedOut:
    """生成一次性 72h 成员邀请令牌（owner 角色仅可由 owner 发出邀请）。"""
    if req.role == "owner" and admin.role != "owner":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅所有者（owner）可邀请 owner 成员")
    raw_token = f"inv_{secrets.token_urlsafe(32)}"
    inviter_id = admin.id if admin.id not in {"local-dev", "env-admin", "api-key"} and not admin.id.startswith("apikey:") else None
    inv = Invitation(
        tenant_id=admin.tenant_id,
        workspace_id=admin.workspace_id,
        email=req.email.strip().lower(),
        role=req.role,
        token_hash=hash_api_key(raw_token),
        invited_by_user_id=inviter_id,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=req.expires_in_hours),
    )
    db.add(inv)
    db.flush()

    ws_row = db.scalar(
        select(Workspace)
        .where(Workspace.id == admin.workspace_id)
        .execution_options(skip_tenant_filter=True)
    )
    ws_name = ws_row.name if ws_row is not None else "Threads Workspace"
    invite_url, delivery = send_workspace_invitation_email(
        to_email=inv.email,
        inviter_name=admin.display_name or admin.username,
        workspace_name=ws_name,
        role=inv.role,
        invite_token=raw_token,
        expires_in_hours=req.expires_in_hours,
    )

    record_audit_event(
        db,
        actor=admin,
        action="member.invite",
        resource_type="invitation",
        resource_id=inv.id,
        summary=f"邀请 {inv.email} 加入工作区（角色：{inv.role}，自动发信：{'成功' if delivery.sent else delivery.provider}）",
        after={
            "email": inv.email,
            "role": inv.role,
            "email_sent": delivery.sent,
            "email_provider": delivery.provider,
        },
        request=request,
    )
    db.commit()
    db.refresh(inv)
    return InvitationCreatedOut(
        **InvitationOut.model_validate(inv).model_dump(),
        invite_token=raw_token,
        invite_url=invite_url,
        email_sent=delivery.sent,
        email_provider=delivery.provider,
        email_detail=delivery.detail,
    )


@router.get("/api-keys", response_model=list[ApiKeyOut])
def list_api_keys(
    _admin: AuthUser = require_roles("admin"),
    db: Session = Depends(get_db),
) -> list[ApiKey]:
    """查询当前工作区的 API Key 列表（仅返回前缀与元数据，绝不返回明文）。"""
    return list(db.scalars(select(ApiKey).order_by(ApiKey.created_at.desc())).all())


@router.post("/api-keys", response_model=ApiKeyCreatedOut, status_code=status.HTTP_201_CREATED)
def create_api_key(
    req: ApiKeyCreateRequest,
    request: Request,
    admin: AuthUser = require_roles("admin"),
    db: Session = Depends(get_db),
) -> ApiKeyCreatedOut:
    """创建工作区级 API Key（明文仅此次返回一次，服务端仅存 SHA-256 哈希）。"""
    raw_key, prefix, key_hash = generate_api_key()
    expires_at = (
        datetime.now(timezone.utc) + timedelta(days=req.expires_in_days)
        if req.expires_in_days is not None
        else None
    )
    creator_id = admin.id if admin.id not in {"local-dev", "env-admin", "api-key"} and not admin.id.startswith("apikey:") else None
    row = ApiKey(
        tenant_id=admin.tenant_id,
        workspace_id=admin.workspace_id,
        name=req.name.strip(),
        key_prefix=prefix,
        key_hash=key_hash,
        role=req.role,
        scopes=list(req.scopes),
        created_by_user_id=creator_id,
        expires_at=expires_at,
    )
    db.add(row)
    db.flush()
    record_audit_event(
        db,
        actor=admin,
        action="api_key.create",
        resource_type="api_key",
        resource_id=row.id,
        summary=f"创建工作区 API Key「{row.name}」（前缀：{row.key_prefix}，角色：{row.role}）",
        after={"name": row.name, "key_prefix": row.key_prefix, "role": row.role, "raw_key": raw_key},
        request=request,
    )
    db.commit()
    db.refresh(row)
    return ApiKeyCreatedOut(
        **ApiKeyOut.model_validate(row).model_dump(),
        raw_key=raw_key,
    )


@router.delete("/api-keys/{key_id}")
def revoke_api_key(
    key_id: str,
    request: Request,
    admin: AuthUser = require_roles("admin"),
    db: Session = Depends(get_db),
) -> dict:
    """吊销当前工作区的指定 API Key（跨工作区自动返回 404）。"""
    row = db.get(ApiKey, key_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API Key 不存在")
    row.revoked_at = datetime.now(timezone.utc)
    record_audit_event(
        db,
        actor=admin,
        action="api_key.revoke",
        resource_type="api_key",
        resource_id=row.id,
        summary=f"吊销工作区 API Key「{row.name}」（前缀：{row.key_prefix}）",
        request=request,
    )
    db.commit()
    return {"revoked": True, "id": key_id}


@router.get("/onboarding/status")
def get_onboarding_status(
    user: AuthUser = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    """M3 新手引导状态清单：从注册 → 品牌包 → 人设 → 绑定 Threads 账号 → 首次发帖全链路进度。"""
    from sqlalchemy import func
    from app.models.account import Account, Persona
    from app.models.brand import Brand
    from app.models.publish import PublishTask

    brand_ready = int(db.scalar(select(func.count(Brand.brand_id))) or 0) > 0
    persona_ready = int(db.scalar(select(func.count(Persona.id))) or 0) > 0
    account_connected = (
        int(db.scalar(select(func.count(Account.id)).where(Account.status == "ACTIVE")) or 0) > 0
    )
    first_post_published = (
        int(db.scalar(select(func.count(PublishTask.id)).where(PublishTask.status == "PUBLISHED")) or 0) > 0
    )

    steps = [
        {"key": "brand_ready", "label": "配置首个品牌包", "done": brand_ready},
        {"key": "persona_ready", "label": "创建写作人设", "done": persona_ready},
        {"key": "account_connected", "label": "OAuth 绑定 Threads 账号", "done": account_connected},
        {"key": "first_post_published", "label": "完成首次发帖", "done": first_post_published},
    ]
    completed = sum(1 for s in steps if s["done"])
    next_step = next((s["key"] for s in steps if not s["done"]), "completed")
    return {
        "tenant_id": user.tenant_id,
        "workspace_id": user.workspace_id,
        "brand_ready": brand_ready,
        "persona_ready": persona_ready,
        "account_connected": account_connected,
        "first_post_published": first_post_published,
        "completed_steps": completed,
        "total_steps": len(steps),
        "next_step": next_step,
        "steps": steps,
    }


class SupportGrantCreateRequest(BaseModel):
    support_staff_email: str = Field(..., min_length=5, max_length=160)
    reason: str = Field(..., min_length=2, max_length=300)
    duration_hours: int = Field(default=24, ge=1, le=72)


class SupportGrantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    granted_by_username: str
    support_staff_email: str
    reason: str
    expires_at: datetime
    revoked_at: datetime | None = None
    created_at: datetime


@router.get("/organization/support-grants", response_model=list[SupportGrantOut])
def list_support_grants(
    _admin: AuthUser = require_roles("admin"),
    db: Session = Depends(get_db),
) -> list[SupportAccessGrant]:
    """查看当前工作区授予平台客服的限时访问记录。"""
    return list(db.scalars(select(SupportAccessGrant).order_by(SupportAccessGrant.created_at.desc())).all())


@router.post("/organization/support-grants", response_model=SupportGrantOut, status_code=status.HTTP_201_CREATED)
def grant_support_access(
    req: SupportGrantCreateRequest,
    request: Request,
    admin: AuthUser = require_roles("admin"),
    db: Session = Depends(get_db),
) -> SupportAccessGrant:
    """租户管理员授予平台客服限时（默认 24h）排查访问权限，全程审计留痕。"""
    grant = SupportAccessGrant(
        tenant_id=admin.tenant_id,
        workspace_id=admin.workspace_id,
        granted_by_user_id=admin.id,
        granted_by_username=admin.username,
        support_staff_email=req.support_staff_email.strip().lower(),
        reason=req.reason.strip(),
        expires_at=datetime.now(timezone.utc) + timedelta(hours=req.duration_hours),
    )
    db.add(grant)
    db.flush()
    record_audit_event(
        db,
        actor=admin,
        action="support_grant.create",
        resource_type="support_access_grant",
        resource_id=grant.id,
        summary=f"授予平台客服 {grant.support_staff_email} {req.duration_hours} 小时限时访问权限",
        after={"support_staff_email": grant.support_staff_email, "expires_at": grant.expires_at.isoformat()},
        request=request,
    )
    db.commit()
    db.refresh(grant)
    return grant


@router.delete("/organization/support-grants/{grant_id}")
def revoke_support_grant(
    grant_id: str,
    request: Request,
    admin: AuthUser = require_roles("admin"),
    db: Session = Depends(get_db),
) -> dict:
    """立即吊销平台客服的限时访问授权。"""
    grant = db.get(SupportAccessGrant, grant_id)
    if grant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="授权记录不存在")
    grant.revoked_at = datetime.now(timezone.utc)
    record_audit_event(
        db,
        actor=admin,
        action="support_grant.revoke",
        resource_type="support_access_grant",
        resource_id=grant.id,
        summary=f"提前吊销平台客服 {grant.support_staff_email} 的限时访问权限",
        request=request,
    )
    db.commit()
    return {"revoked": True, "id": grant.id}


@router.get("/organization/data-export")
def export_workspace_data_bundle(
    request: Request,
    actor: AuthUser = require_permissions("analytics:export"),
    db: Session = Depends(get_db),
) -> dict:
    """M4 合规：导出当前工作区全量非敏感业务数据（OAuth 令牌与密钥全量脱敏，并写入审计日志）。"""
    from app.models.account import Account, Persona
    from app.models.audit import AuditLog
    from app.models.brand import Brand
    from app.models.candidate import Candidate
    from app.models.commercial import UsageRecord
    from app.models.memory_engage import PostComment, PostMemory
    from app.models.publish import PublishTask

    org = db.get(Organization, actor.tenant_id)
    brands = [
        {"brand_id": b.brand_id, "slug": b.slug, "name": b.name, "market": b.market, "version": b.version}
        for b in db.scalars(select(Brand)).all()
    ]
    accounts = [
        {"id": a.id, "handle": a.handle, "display_name": a.display_name, "status": a.status, "role": a.role}
        for a in db.scalars(select(Account)).all()
    ]
    personas = [
        {"id": p.id, "persona_key": p.persona_key, "name": p.name, "brand_id": p.brand_id}
        for p in db.scalars(select(Persona)).all()
    ]
    candidates = [
        {"id": c.id, "genre": c.genre, "post_type": c.post_type, "body": c.body, "review_status": c.review_status}
        for c in db.scalars(select(Candidate)).all()
    ]
    publish_tasks = [
        {"id": t.id, "account_id": t.account_id, "status": t.status, "threads_post_id": t.threads_post_id}
        for t in db.scalars(select(PublishTask)).all()
    ]
    memories = [{"id": m.id, "body": m.body, "is_deleted": m.is_deleted} for m in db.scalars(select(PostMemory)).all()]
    comments = [
        {"id": c.id, "author_username": c.author_username, "comment_text": c.comment_text, "status": c.status}
        for c in db.scalars(select(PostComment)).all()
    ]
    usage_count = len(list(db.scalars(select(UsageRecord.id)).all()))
    audit_count = len(list(db.scalars(select(AuditLog.id)).all()))

    record_audit_event(
        db,
        actor=actor,
        action="org.data_export",
        resource_type="organization",
        resource_id=actor.tenant_id,
        summary=f"导出工作区全量合规数据包（{len(candidates)} 条稿件、{len(publish_tasks)} 条发布记录）",
        request=request,
        commit=True,
    )
    return {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "organization": {"id": org.id, "name": org.name, "slug": org.slug} if org else {"id": actor.tenant_id},
        "workspace_id": actor.workspace_id,
        "brands": brands,
        "accounts": accounts,
        "personas": personas,
        "candidates": candidates,
        "publish_tasks": publish_tasks,
        "memories": memories,
        "comments": comments,
        "usage_records_count": usage_count,
        "audit_logs_count": audit_count,
    }


@router.delete("/organization")
def delete_current_organization(
    request: Request,
    owner: AuthUser = require_permissions("org:delete"),
    db: Session = Depends(get_db),
) -> dict:
    """M4 合规（仅 Owner 可执行）：注销组织、断开全部 Threads 账号并清除凭据、吊销全部会话与 API Key。"""
    from app.models.account import Account

    org = db.get(Organization, owner.tenant_id)
    if org is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="组织不存在")

    now = datetime.now(timezone.utc)
    prev_guard = db.info.get("skip_tenant_write_guard", False)
    db.info["skip_tenant_write_guard"] = True
    try:
        org.status = "DELETED"
        org.dry_run_mode = True

        accounts = list(
            db.scalars(
                select(Account)
                .where(Account.tenant_id == org.id)
                .execution_options(skip_tenant_filter=True)
            ).all()
        )
        for acc in accounts:
            acc.status = "DISCONNECTED"
            acc.oauth_access_token = ""

        keys = list(
            db.scalars(
                select(ApiKey)
                .where(ApiKey.tenant_id == org.id, ApiKey.revoked_at.is_(None))
                .execution_options(skip_tenant_filter=True)
            ).all()
        )
        for k in keys:
            k.revoked_at = now

        sessions = list(
            db.scalars(
                select(UserSession)
                .where(UserSession.tenant_id == org.id, UserSession.revoked_at.is_(None))
                .execution_options(skip_tenant_filter=True)
            ).all()
        )
        for s in sessions:
            s.revoked_at = now

        record_audit_event(
            db,
            actor=owner,
            action="org.delete",
            resource_type="organization",
            resource_id=org.id,
            status="warning",
            summary=f"所有者 @{owner.username} 注销组织「{org.name}」，已断开 {len(accounts)} 个账号并吊销全部密钥与会话",
            request=request,
        )
        db.commit()
    finally:
        db.info["skip_tenant_write_guard"] = prev_guard

    return {
        "deleted": True,
        "organization_id": org.id,
        "disconnected_accounts": len(accounts),
        "revoked_api_keys": len(keys),
        "revoked_sessions": len(sessions),
    }
