"""Threads OAuth 2.0 one-click connect wizard API endpoints (/api/v1/oauth/threads/*)."""

from __future__ import annotations

from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import AuthUser, rate_limit, require_roles
from app.services.threads_oauth import (
    build_threads_authorize_url,
    complete_mock_oauth_connect,
    complete_threads_oauth_callback,
    get_oauth_preflight,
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
