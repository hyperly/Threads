"""Threads OAuth 2.0 one-click connect wizard API endpoints (/api/v1/oauth/threads/*)."""

from __future__ import annotations

from urllib.parse import parse_qs, urlencode
import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import AuthUser, rate_limit, require_permissions, require_roles
from app.models.commercial import DataDeletionRequest
from app.models.tenancy import TenantMetaApp
from app.services.audit_service import record_audit_event
from app.services.threads_oauth import (
    DEFAULT_REQUIRED_SCOPES,
    build_threads_authorize_url,
    complete_mock_oauth_connect,
    complete_threads_oauth_callback,
    get_oauth_preflight,
    handle_meta_data_deletion,
    handle_meta_deauthorize,
)
from app.services.threads_publisher import sanitize_error_message

router = APIRouter(prefix="/oauth/threads", tags=["threads-oauth"])


class OAuthPreflightResponse(BaseModel):
    app_name: str
    app_id_configured: bool
    app_secret_configured: bool
    redirect_uri: str
    redirect_uri_is_https: bool
    required_scopes: list[str]
    dry_run_mode: bool
    ready_for_live_oauth: bool
    missing_items: list[str]


class OAuthScheduleConfig(BaseModel):
    posts_per_day: int = Field(default=1, ge=1, le=20)
    window_start: str = Field(default="19:00", pattern=r"^\d{2}:\d{2}$")
    window_end: str = Field(default="21:00", pattern=r"^\d{2}:\d{2}$")
    randomize_in_window: bool = True


class OAuthStartRequest(BaseModel):
    account_id: str | None = None
    brand_id: str | None = None
    role: str = Field(default="日常号")
    timezone: str = Field(default="America/New_York")
    schedule_config: OAuthScheduleConfig | None = None


class OAuthStartResponse(BaseModel):
    authorize_url: str
    state: str
    expires_in_seconds: int
    redirect_uri: str
    scopes: list[str]


class OAuthMockCompleteRequest(BaseModel):
    handle: str = Field(..., min_length=1, max_length=64)
    display_name: str | None = Field(default=None, max_length=128)
    account_id: str | None = None
    brand_id: str | None = None
    role: str = Field(default="日常号")
    timezone: str = Field(default="America/New_York")
    schedule_config: OAuthScheduleConfig | None = None


class OAuthMockCompleteResponse(BaseModel):
    account_id: str
    handle: str
    display_name: str
    mode: str
    token_expires_in_days: int


def _frontend_accounts_redirect(params: dict[str, str]) -> RedirectResponse:
    base = (settings.frontend_base_url or "http://localhost:3000").rstrip("/")
    qs = urlencode(params)
    return RedirectResponse(url=f"{base}/settings/accounts?{qs}", status_code=status.HTTP_302_FOUND)


@router.get("/status", response_model=OAuthPreflightResponse)
def threads_oauth_preflight(db: Session = Depends(get_db)) -> OAuthPreflightResponse:
    """检查 Meta OAuth 一键绑定前置配置状态（App ID / Secret / HTTPS 回调 / 权限清单）。"""
    return OAuthPreflightResponse(**get_oauth_preflight(db))


@router.post(
    "/start",
    response_model=OAuthStartResponse,
    dependencies=[rate_limit("oauth_start", max_requests=20, window_seconds=60)],
)
def threads_oauth_start(
    req: OAuthStartRequest,
    user: AuthUser = require_roles("admin"),
    db: Session = Depends(get_db),
) -> OAuthStartResponse:
    """生成带防伪签名 state 的 Meta Threads OAuth 授权链接。"""
    try:
        res = build_threads_authorize_url(
            db,
            initiated_by=user.username,
            account_id=req.account_id,
            brand_id=req.brand_id,
            role=req.role,
            timezone_str=req.timezone,
            schedule_config=req.schedule_config.model_dump() if req.schedule_config else None,
        )
        return OAuthStartResponse(**res)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.get("/callback")
def threads_oauth_callback(
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    error_description: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """Meta Threads OAuth 回调端点：校验 state、换取 60 天长效 Token、写入账号并回跳前端。"""
    if error:
        reason = sanitize_error_message(error_description or error)
        return _frontend_accounts_redirect({"oauth": "error", "reason": reason[:200]})

    if not code or not state:
        return _frontend_accounts_redirect({"oauth": "error", "reason": "回调参数不完整（缺少 code 或 state）"})

    try:
        acc, created = complete_threads_oauth_callback(db, code=code, state=state)
        return _frontend_accounts_redirect(
            {
                "oauth": "success",
                "handle": acc.handle,
                "mode": "created" if created else "updated",
            }
        )
    except Exception as exc:
        reason = sanitize_error_message(str(exc))
        return _frontend_accounts_redirect({"oauth": "error", "reason": reason[:200]})


@router.post(
    "/mock-complete",
    response_model=OAuthMockCompleteResponse,
    dependencies=[rate_limit("oauth_mock", max_requests=20, window_seconds=60)],
)
def threads_oauth_mock_complete(
    req: OAuthMockCompleteRequest,
    _admin: AuthUser = require_roles("admin"),
    db: Session = Depends(get_db),
) -> OAuthMockCompleteResponse:
    """仅限演练模式（THREADS_PUBLISH_DRY_RUN=true）：模拟完成 OAuth 一键绑定体验。"""
    try:
        acc, created = complete_mock_oauth_connect(
            db,
            handle=req.handle,
            display_name=req.display_name,
            account_id=req.account_id,
            brand_id=req.brand_id,
            role=req.role,
            timezone_str=req.timezone,
            schedule_config=req.schedule_config.model_dump() if req.schedule_config else None,
        )
        return OAuthMockCompleteResponse(
            account_id=acc.id,
            handle=acc.handle,
            display_name=acc.display_name,
            mode="created" if created else "updated",
            token_expires_in_days=60,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


class TenantMetaAppUpsertRequest(BaseModel):
    app_name: str = Field(..., min_length=1, max_length=128)
    threads_app_id: str = Field(..., min_length=1, max_length=128)
    threads_app_secret: str | None = Field(default=None, max_length=256)
    redirect_uri: str = Field(..., min_length=8, max_length=512)
    required_scopes: list[str] = Field(default_factory=lambda: list(DEFAULT_REQUIRED_SCOPES))
    is_active: bool = True


@router.get("/tenant-app")
def get_tenant_byo_meta_app(
    admin: AuthUser = require_permissions("integration:manage"),
    db: Session = Depends(get_db),
) -> dict:
    """企业版自带 Meta App（BYO App）配置查询（App Secret 永不返回明文）。"""
    row = db.scalar(
        select(TenantMetaApp)
        .where(TenantMetaApp.tenant_id == admin.tenant_id)
        .execution_options(skip_tenant_filter=True)
    )
    if row is None:
        return {"configured": False, "app_name": "", "threads_app_id": "", "secret_configured": False, "redirect_uri": "", "is_active": False}
    return {
        "configured": True,
        "app_name": row.app_name,
        "threads_app_id": row.threads_app_id,
        "secret_configured": bool((row.threads_app_secret or "").strip()),
        "redirect_uri": row.redirect_uri,
        "required_scopes": list(row.required_scopes or DEFAULT_REQUIRED_SCOPES),
        "is_active": row.is_active,
    }


@router.put("/tenant-app")
def upsert_tenant_byo_meta_app(
    req: TenantMetaAppUpsertRequest,
    request: Request,
    admin: AuthUser = require_permissions("integration:manage"),
    db: Session = Depends(get_db),
) -> dict:
    """配置企业版租户自带 Meta App（App Secret 加密落库，审计脱敏）。"""
    row = db.scalar(
        select(TenantMetaApp)
        .where(TenantMetaApp.tenant_id == admin.tenant_id)
        .execution_options(skip_tenant_filter=True)
    )
    if row is None:
        row = TenantMetaApp(tenant_id=admin.tenant_id)
        db.add(row)
    row.app_name = req.app_name.strip()
    row.threads_app_id = req.threads_app_id.strip()
    if req.threads_app_secret is not None and req.threads_app_secret.strip():
        row.threads_app_secret = req.threads_app_secret.strip()
    row.redirect_uri = req.redirect_uri.strip()
    row.required_scopes = list(req.required_scopes or DEFAULT_REQUIRED_SCOPES)
    row.is_active = req.is_active

    record_audit_event(
        db,
        actor=admin,
        action="oauth.update_tenant_meta_app",
        resource_type="tenant_meta_app",
        resource_id=admin.tenant_id,
        summary=f"更新企业自带 Meta App「{row.app_name}」（App ID: {row.threads_app_id}）",
        after={"app_name": row.app_name, "threads_app_id": row.threads_app_id, "threads_app_secret": req.threads_app_secret},
        request=request,
    )
    db.commit()
    return get_tenant_byo_meta_app(admin=admin, db=db)


async def _extract_signed_request(request: Request) -> str:
    raw = (await request.body()).decode("utf-8", errors="ignore").strip()
    if not raw:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="缺少 signed_request")
    ct = (request.headers.get("content-type") or "").lower()
    if "application/json" in ct or raw.startswith("{"):
        try:
            sr = str(json.loads(raw).get("signed_request") or "").strip()
            if sr:
                return sr
        except Exception:
            pass
    parsed = parse_qs(raw, keep_blank_values=False)
    sr = (parsed.get("signed_request") or [""])[0].strip()
    if not sr:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="缺少 signed_request 参数")
    return sr


@router.post("/deauthorize")
async def meta_deauthorize_callback(
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    """Meta App Review 必备：取消授权回调（校验 signed_request，立即断开对应 Threads 账号并清空 Token）。"""
    signed_request = await _extract_signed_request(request)
    try:
        return handle_meta_deauthorize(db, signed_request=signed_request)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/data-deletion")
async def meta_data_deletion_callback(
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    """Meta App Review 必备：数据删除回调（校验 signed_request，脱敏清除关联数据并返回确认码与查询 URL）。"""
    signed_request = await _extract_signed_request(request)
    try:
        return handle_meta_data_deletion(db, signed_request=signed_request)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/data-deletion/{confirmation_code}")
def get_meta_data_deletion_status(
    confirmation_code: str,
    db: Session = Depends(get_db),
) -> dict:
    """Meta 合规数据删除状态查询端点（凭 confirmation_code 公开查询）。"""
    row = db.get(DataDeletionRequest, confirmation_code)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Data deletion request not found")
    return {
        "confirmation_code": row.confirmation_code,
        "status": row.status,
        "summary": row.summary,
        "created_at": row.created_at.isoformat(),
    }
