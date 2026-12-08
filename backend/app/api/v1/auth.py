"""Multi-user RBAC session authentication endpoints (SEC-01)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import (
    CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    AuthUser,
    create_session_token,
    hash_api_key,
    hash_password,
    rate_limit,
    require_auth,
    resolve_local_dev_user,
    resolve_session_user,
    verify_admin_credentials,
    verify_password,
)
from app.core.tenancy import DEFAULT_TENANT_ID, DEFAULT_WORKSPACE_ID, bind_session_tenant
from app.models.billing import WorkspaceSubscription
from app.models.brand import Brand, BrandVersion
from app.models.tenancy import Invitation, Membership, Organization, UserSession, Workspace, ensure_default_tenant_and_workspace
from app.models.user import User
from app.services.audit_service import record_audit_event

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=256)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=256)
    new_password: str = Field(..., min_length=8, max_length=256)


class AcceptInvitationRequest(BaseModel):
    token: str = Field(..., min_length=16, max_length=256)
    username: str = Field(..., min_length=2, max_length=64, pattern=r"^[a-zA-Z0-9_.\-]+$")
    display_name: str = Field(..., min_length=1, max_length=128)
    password: str = Field(..., min_length=8, max_length=256)


class SelfRegisterRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=64, pattern=r"^[a-zA-Z0-9_.\-]+$")
    display_name: str = Field(..., min_length=1, max_length=128)
    password: str = Field(..., min_length=8, max_length=256)
    organization_name: str = Field(..., min_length=2, max_length=128)
    brand_name: str = Field(..., min_length=1, max_length=128)
    market: str = Field(default="US", min_length=2, max_length=16)
    billing_email: str = Field(default="billing@workspace.local", min_length=5, max_length=160)


def _issue_session_cookie(
    response: Response,
    *,
    user_id: str,
    username: str,
    role: str,
    tenant_id: str = DEFAULT_TENANT_ID,
    workspace_id: str = DEFAULT_WORKSPACE_ID,
    db: Session | None = None,
    request: Request | None = None,
) -> str:
    token = create_session_token(
        username,
        user_id=user_id,
        role=role,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
    )
    ttl = max(300, int(settings.api_session_ttl_seconds or 86400))
    is_prod = (settings.environment or "").strip().lower() not in {"development", "dev", "test", "testing", "local"}
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=is_prod,
        samesite="lax",
        max_age=ttl,
        path="/",
    )
    csrf_token = secrets.token_urlsafe(24)
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        secure=is_prod,
        samesite="lax",
        max_age=ttl,
        path="/",
    )
    if db is not None and user_id not in {"local-dev", "env-admin", "api-key", "public"}:
        prev_guard = db.info.get("skip_tenant_write_guard", False)
        db.info["skip_tenant_write_guard"] = True
        try:
            db.add(
                UserSession(
                    tenant_id=tenant_id,
                    workspace_id=workspace_id,
                    user_id=user_id,
                    token_hash=hash_api_key(token),
                    expires_at=datetime.now(timezone.utc) + timedelta(seconds=ttl),
                    ip_address=request.client.host if (request and request.client) else None,
                    user_agent=(request.headers.get("user-agent") or "")[:256] if request else None,
                )
            )
            db.flush()
        finally:
            db.info["skip_tenant_write_guard"] = prev_guard
    return token


def _resolve_login_workspace(db: Session, user: User) -> tuple[str, str, str]:
    mem = db.scalar(
        select(Membership)
        .where(Membership.user_id == user.id, Membership.status == "ACTIVE")
        .order_by(Membership.created_at.asc())
        .execution_options(skip_tenant_filter=True)
    )
    if mem is not None:
        return mem.tenant_id, mem.workspace_id, mem.role
    ensure_default_tenant_and_workspace(db)
    return DEFAULT_TENANT_ID, DEFAULT_WORKSPACE_ID, user.role


@router.get("/me")
def get_auth_status(request: Request, db: Session = Depends(get_db)) -> dict:
    """Return current authentication requirement & active RBAC user profile."""
    if not settings.api_auth_enabled:
        local_user = resolve_local_dev_user(request, db)
        return {
            "auth_enabled": False,
            "authenticated": True,
            "user_id": local_user.id,
            "username": local_user.username,
            "display_name": local_user.display_name,
            "role": local_user.role,
            "tenant_id": local_user.tenant_id,
            "workspace_id": local_user.workspace_id,
        }
    user = resolve_session_user(request, db)
    if user is None:
        return {
            "auth_enabled": True,
            "authenticated": False,
            "user_id": None,
            "username": None,
            "display_name": None,
            "role": None,
            "tenant_id": None,
            "workspace_id": None,
        }
    return {
        "auth_enabled": True,
        "authenticated": True,
        "user_id": user.id,
        "username": user.username,
        "display_name": user.display_name,
        "role": user.role,
        "tenant_id": user.tenant_id,
        "workspace_id": user.workspace_id,
    }


@router.get("/me/permissions")
def get_my_permissions(user: AuthUser = Depends(require_auth)) -> dict:
    """Return authoritative resource:action permission list for the active user/workspace."""
    return {
        "user_id": user.id,
        "username": user.username,
        "role": user.role,
        "tenant_id": user.tenant_id,
        "workspace_id": user.workspace_id,
        "permissions": sorted(user.permissions),
    }


@router.post("/login", dependencies=[rate_limit("auth_login", max_requests=10, window_seconds=60)])
def login(
    req: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    """Authenticate against DB users (or bootstrap env admin) and issue a signed HttpOnly cookie."""
    if not settings.api_auth_enabled:
        return {
            "authenticated": True,
            "user_id": "local-dev",
            "username": "local-dev",
            "display_name": "本地运营",
            "role": "admin",
            "auth_enabled": False,
        }

    uname = req.username.strip()
    db_user = db.scalar(select(User).where(User.username == uname))
    if db_user is not None:
        if not db_user.is_active:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="该账号已被停用，请联系管理员")
        if not verify_password(req.password, db_user.password_hash):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户名或密码错误")
        db_user.last_login_at = datetime.now(timezone.utc)
        tid, wid, eff_role = _resolve_login_workspace(db, db_user)
        _issue_session_cookie(
            response,
            user_id=db_user.id,
            username=db_user.username,
            role=eff_role,
            tenant_id=tid,
            workspace_id=wid,
            db=db,
            request=request,
        )
        bind_session_tenant(db, tenant_id=tid, workspace_id=wid)
        record_audit_event(
            db,
            actor=AuthUser(
                id=db_user.id,
                username=db_user.username,
                display_name=db_user.display_name,
                role=eff_role,
                tenant_id=tid,
                workspace_id=wid,
            ),
            action="auth.login",
            resource_type="user",
            resource_id=db_user.id,
            summary=f"成员 @{db_user.username} 登录工作台（角色：{eff_role}）",
            request=request,
        )
        db.commit()
        return {
            "authenticated": True,
            "user_id": db_user.id,
            "username": db_user.username,
            "display_name": db_user.display_name,
            "role": eff_role,
            "tenant_id": tid,
            "workspace_id": wid,
            "auth_enabled": True,
        }

    # Fallback: env bootstrap admin (auto-creates DB admin row + default Org/Workspace membership on first login)
    if verify_admin_credentials(uname, req.password):
        org, ws = ensure_default_tenant_and_workspace(db)
        admin_user = User(
            username=uname,
            display_name="系统管理员",
            role="admin",
            password_hash=hash_password(req.password),
            is_active=True,
            last_login_at=datetime.now(timezone.utc),
        )
        db.add(admin_user)
        db.flush()
        db.add(
            Membership(
                tenant_id=org.id,
                workspace_id=ws.id,
                user_id=admin_user.id,
                role="owner",
                status="ACTIVE",
            )
        )
        _issue_session_cookie(
            response,
            user_id=admin_user.id,
            username=admin_user.username,
            role="owner",
            tenant_id=org.id,
            workspace_id=ws.id,
            db=db,
            request=request,
        )
        bind_session_tenant(db, tenant_id=org.id, workspace_id=ws.id)
        record_audit_event(
            db,
            actor=AuthUser(
                id=admin_user.id,
                username=admin_user.username,
                display_name=admin_user.display_name,
                role="owner",
                tenant_id=org.id,
                workspace_id=ws.id,
            ),
            action="auth.bootstrap_login",
            resource_type="user",
            resource_id=admin_user.id,
            summary=f"初始管理员 @{admin_user.username} 完成首次引导登录",
            request=request,
        )
        db.commit()
        db.refresh(admin_user)
        return {
            "authenticated": True,
            "user_id": admin_user.id,
            "username": admin_user.username,
            "display_name": admin_user.display_name,
            "role": admin_user.role,
            "tenant_id": org.id,
            "workspace_id": ws.id,
            "auth_enabled": True,
        }

    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户名或密码错误")


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    """Revoke server-tracked session record (preventing cookie replay) and clear cookies."""
    cookie_token = request.cookies.get(SESSION_COOKIE_NAME)
    if cookie_token:
        sess_row = db.scalar(
            select(UserSession)
            .where(UserSession.token_hash == hash_api_key(cookie_token), UserSession.revoked_at.is_(None))
            .execution_options(skip_tenant_filter=True)
        )
        if sess_row is not None:
            prev_guard = db.info.get("skip_tenant_write_guard", False)
            db.info["skip_tenant_write_guard"] = True
            try:
                sess_row.revoked_at = datetime.now(timezone.utc)
                db.commit()
            finally:
                db.info["skip_tenant_write_guard"] = prev_guard
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    response.delete_cookie(key=CSRF_COOKIE_NAME, path="/")
    return {"authenticated": False}


@router.post("/logout-all")
def logout_all_sessions(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    """Revoke ALL active sessions for the currently authenticated user across devices."""
    user = resolve_session_user(request, db)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未登录")
    now = datetime.now(timezone.utc)
    rows = list(
        db.scalars(
            select(UserSession)
            .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
            .execution_options(skip_tenant_filter=True)
        ).all()
    )
    prev_guard = db.info.get("skip_tenant_write_guard", False)
    db.info["skip_tenant_write_guard"] = True
    try:
        for r in rows:
            r.revoked_at = now
        bind_session_tenant(db, tenant_id=user.tenant_id, workspace_id=user.workspace_id)
        record_audit_event(
            db,
            actor=user,
            action="auth.logout_all",
            resource_type="user",
            resource_id=user.id,
            summary=f"成员 @{user.username} 吊销全部 {len(rows)} 个在线会话",
            request=request,
        )
        db.commit()
    finally:
        db.info["skip_tenant_write_guard"] = prev_guard
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    response.delete_cookie(key=CSRF_COOKIE_NAME, path="/")
    return {"revoked_count": len(rows), "authenticated": False}


@router.post("/change-password")
def change_own_password(
    req: ChangePasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    """Allow the currently authenticated DB user to update their own password and revoke other sessions."""
    user = resolve_session_user(request, db)
    if user is None or user.id in {"local-dev", "env-admin", "api-key", "public"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="当前未以数据库账号登录，无法修改密码")
    db_user = db.get(User, user.id)
    if db_user is None or not db_user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="账号不可用")
    if not verify_password(req.current_password, db_user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="当前密码不正确")
    db_user.password_hash = hash_password(req.new_password)

    # Revoke all other sessions for this user on password change
    current_token = request.cookies.get(SESSION_COOKIE_NAME)
    current_hash = hash_api_key(current_token) if current_token else None
    other_sessions = list(
        db.scalars(
            select(UserSession)
            .where(UserSession.user_id == db_user.id, UserSession.revoked_at.is_(None))
            .execution_options(skip_tenant_filter=True)
        ).all()
    )
    now = datetime.now(timezone.utc)
    prev_guard = db.info.get("skip_tenant_write_guard", False)
    db.info["skip_tenant_write_guard"] = True
    try:
        for s in other_sessions:
            if current_hash and s.token_hash == current_hash:
                continue
            s.revoked_at = now
        bind_session_tenant(db, tenant_id=user.tenant_id, workspace_id=user.workspace_id)
        record_audit_event(
            db,
            actor=user,
            action="auth.change_password",
            resource_type="user",
            resource_id=db_user.id,
            summary=f"成员 @{db_user.username} 修改个人登录密码并清理其他在线会话",
            request=request,
        )
        db.commit()
    finally:
        db.info["skip_tenant_write_guard"] = prev_guard
    return {"updated": True}


@router.post("/invitations/accept", status_code=status.HTTP_201_CREATED)
def accept_invitation(
    req: AcceptInvitationRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    """Accept a single-use 72h workspace invitation token, provision user+membership, and log in."""
    inv = db.scalar(
        select(Invitation)
        .where(Invitation.token_hash == hash_api_key(req.token.strip()))
        .execution_options(skip_tenant_filter=True)
    )
    if inv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="邀请链接无效")
    if inv.accepted_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="该邀请链接已被使用")
    exp = inv.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="邀请链接已过期，请联系管理员重新邀请")

    uname = req.username.strip()
    if db.scalar(select(User).where(User.username == uname)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"用户名 '{uname}' 已被占用")

    legacy_user_role = "admin" if inv.role in {"owner", "admin"} else ("reviewer" if inv.role == "reviewer" else "operator")
    new_user = User(
        username=uname,
        display_name=req.display_name.strip(),
        role=legacy_user_role,
        password_hash=hash_password(req.password),
        is_active=True,
        last_login_at=datetime.now(timezone.utc),
    )
    db.add(new_user)
    db.flush()

    prev_guard = db.info.get("skip_tenant_write_guard", False)
    db.info["skip_tenant_write_guard"] = True
    try:
        db.add(
            Membership(
                tenant_id=inv.tenant_id,
                workspace_id=inv.workspace_id,
                user_id=new_user.id,
                role=inv.role,
                status="ACTIVE",
            )
        )
        inv.accepted_at = datetime.now(timezone.utc)
        _issue_session_cookie(
            response,
            user_id=new_user.id,
            username=new_user.username,
            role=inv.role,
            tenant_id=inv.tenant_id,
            workspace_id=inv.workspace_id,
            db=db,
            request=request,
        )
        bind_session_tenant(db, tenant_id=inv.tenant_id, workspace_id=inv.workspace_id)
        record_audit_event(
            db,
            actor=AuthUser(
                id=new_user.id,
                username=new_user.username,
                display_name=new_user.display_name,
                role=inv.role,
                tenant_id=inv.tenant_id,
                workspace_id=inv.workspace_id,
            ),
            action="member.accept_invite",
            resource_type="invitation",
            resource_id=inv.id,
            summary=f"受邀成员 @{new_user.username}（{inv.email}）接受邀请加入工作区，角色：{inv.role}",
            request=request,
        )
        db.commit()
    finally:
        db.info["skip_tenant_write_guard"] = prev_guard

    return {
        "authenticated": True,
        "user_id": new_user.id,
        "username": new_user.username,
        "display_name": new_user.display_name,
        "role": inv.role,
        "tenant_id": inv.tenant_id,
        "workspace_id": inv.workspace_id,
    }


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    dependencies=[rate_limit("auth_register", max_requests=10, window_seconds=60)],
)
def self_register_tenant(
    req: SelfRegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    """M3 自助注册闭环：新客户自助建组织 + 工作区 + Owner 账号 + 14 天试用订阅 + 初始品牌包（零 Duet 硬编码）。"""
    import re
    import uuid

    uname = req.username.strip()
    if db.scalar(select(User).where(User.username == uname)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"用户名 '{uname}' 已被注册")

    now = datetime.now(timezone.utc)
    slug_base = re.sub(r"[^a-z0-9]+", "-", req.organization_name.strip().lower()).strip("-") or "org"
    org_slug = f"{slug_base[:40]}-{uuid.uuid4().hex[:6]}"
    org = Organization(
        name=req.organization_name.strip(),
        slug=org_slug,
        status="ACTIVE",
        dry_run_mode=True,
    )
    db.add(org)
    db.flush()

    ws = Workspace(
        tenant_id=org.id,
        name=f"{req.brand_name.strip()} Workspace",
        slug="main",
        status="ACTIVE",
    )
    db.add(ws)
    db.flush()

    user = User(
        username=uname,
        display_name=req.display_name.strip(),
        role="admin",
        password_hash=hash_password(req.password),
        is_active=True,
        last_login_at=now,
    )
    db.add(user)
    db.flush()

    brand_slug = re.sub(r"[^a-z0-9]+", "-", req.brand_name.strip().lower()).strip("-") or "brand"
    brand_pk = f"{brand_slug[:44]}-{uuid.uuid4().hex[:8]}"

    prev_guard = db.info.get("skip_tenant_write_guard", False)
    db.info["skip_tenant_write_guard"] = True
    try:
        db.add(
            Membership(
                tenant_id=org.id,
                workspace_id=ws.id,
                user_id=user.id,
                role="owner",
                status="ACTIVE",
            )
        )
        db.add(
            WorkspaceSubscription(
                tenant_id=org.id,
                workspace_id=ws.id,
                plan_key="trial",
                billing_cycle="monthly",
                status="TRIAL",
                enforce_hard_limits=True,
                billing_email=req.billing_email.strip().lower(),
                cycle_started_at=now,
                cycle_renews_at=now + timedelta(days=14),
                updated_by=user.username,
            )
        )
        brand = Brand(
            brand_id=brand_pk,
            slug=brand_slug,
            tenant_id=org.id,
            workspace_id=ws.id,
            name=req.brand_name.strip(),
            market=req.market.strip().upper(),
            category="Brand",
        )
        db.add(brand)
        db.flush()
        db.add(
            BrandVersion(
                tenant_id=org.id,
                workspace_id=ws.id,
                brand_id=brand.brand_id,
                version=1,
                snapshot={"brand_id": brand.brand_id, "slug": brand.slug, "name": brand.name, "market": brand.market},
                change_note="自助注册初始化品牌包",
                operator=user.username,
            )
        )
        _issue_session_cookie(
            response,
            user_id=user.id,
            username=user.username,
            role="owner",
            tenant_id=org.id,
            workspace_id=ws.id,
            db=db,
            request=request,
        )
        bind_session_tenant(db, tenant_id=org.id, workspace_id=ws.id)
        record_audit_event(
            db,
            actor=AuthUser(
                id=user.id,
                username=user.username,
                display_name=user.display_name,
                role="owner",
                tenant_id=org.id,
                workspace_id=ws.id,
            ),
            action="tenant.register",
            resource_type="organization",
            resource_id=org.id,
            summary=f"新客户自助注册组织「{org.name}」（品牌：{brand.name}，14 天试用）",
            after={"organization_id": org.id, "workspace_id": ws.id, "brand_id": brand.brand_id, "plan": "trial"},
            request=request,
        )
        db.commit()
    finally:
        db.info["skip_tenant_write_guard"] = prev_guard

    return {
        "authenticated": True,
        "user_id": user.id,
        "username": user.username,
        "role": "owner",
        "tenant_id": org.id,
        "workspace_id": ws.id,
        "brand_id": brand.brand_id,
        "brand_slug": brand.slug,
        "plan_key": "trial",
    }
