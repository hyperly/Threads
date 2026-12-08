from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import rate_limit, require_roles
from app.models.account import Account
from app.models.market import ApiSelfTestLog, MetaAppConfig
from app.models.publish import PublishTask
from app.schemas.brand import (
    ApiSelfTestLogOut,
    ApiSelfTestRequest,
    MetaAppConfigOut,
    MetaAppConfigUpdate,
)
from app.services.threads_publisher import DAILY_ACCOUNT_QUOTA, sanitize_error_message, verify_threads_profile

router = APIRouter(prefix="/test-api", tags=["test-api"])


def _mask_secret(secret: str) -> str:
    s = (secret or "").strip()
    if not s:
        return "(未配置)"
    if len(s) <= 8:
        return "****"
    return f"{s[:4]}...{s[-4:]}"


def _get_or_create_config(db: Session) -> MetaAppConfig:
    cfg = db.get(MetaAppConfig, "default")
    if cfg is None:
        cfg = MetaAppConfig(
            id="default",
            app_name="Threads Content Core App",
            threads_app_id="",
            threads_app_secret="",
            redirect_uri="https://localhost:8443/callback",
            required_scopes=[
                "threads_basic",
                "threads_content_publish",
                "threads_manage_insights",
                "threads_manage_replies",
                "threads_read_replies",
            ],
        )
        db.add(cfg)
        db.commit()
        db.refresh(cfg)
    return cfg


def _to_config_out(cfg: MetaAppConfig) -> MetaAppConfigOut:
    return MetaAppConfigOut(
        id=cfg.id,
        app_name=cfg.app_name,
        threads_app_id=cfg.threads_app_id,
        threads_app_secret_masked=_mask_secret(cfg.threads_app_secret),
        redirect_uri=cfg.redirect_uri,
        required_scopes=list(cfg.required_scopes or []),
        updated_at=cfg.updated_at,
    )


@router.get("/config", response_model=MetaAppConfigOut)
def get_meta_app_config(db: Session = Depends(get_db)) -> MetaAppConfigOut:
    """获取 Meta Test API 应用配置（Secret 遮挡显示，API-1）。"""
    return _to_config_out(_get_or_create_config(db))


@router.put("/config", response_model=MetaAppConfigOut, dependencies=[require_roles("admin")])
def update_meta_app_config(req: MetaAppConfigUpdate, db: Session = Depends(get_db)) -> MetaAppConfigOut:
    """更新 Meta Test API 应用配置（API-1）。"""
    cfg = _get_or_create_config(db)
    cfg.app_name = req.app_name.strip()
    cfg.threads_app_id = req.threads_app_id.strip()
    if req.threads_app_secret is not None and req.threads_app_secret.strip():
        cfg.threads_app_secret = req.threads_app_secret.strip()
    cfg.redirect_uri = req.redirect_uri.strip()
    cfg.required_scopes = list(req.required_scopes)
    db.commit()
    db.refresh(cfg)
    return _to_config_out(cfg)


@router.post(
    "/selftest",
    response_model=ApiSelfTestLogOut,
    dependencies=[rate_limit("test_api_selftest", max_requests=30, window_seconds=60)],
)
def run_api_selftest(req: ApiSelfTestRequest, db: Session = Depends(get_db)) -> ApiSelfTestLog:
    """PRD-v5.1 API-5 一键自测：验证 Token / 模拟发布 / 查询剩余发帖额度，每次自测留痕。"""
    acc = db.get(Account, req.account_id)
    if acc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Account '{req.account_id}' not found")

    now = datetime.now(timezone.utc)
    passed = False
    summary = ""
    detail: dict = {"handle": acc.handle, "tester_invite_status": acc.tester_invite_status}

    if req.test_type == "verify_token":
        try:
            profile = verify_threads_profile(acc.oauth_access_token)
            if profile.get("name"):
                acc.display_name = str(profile["name"])
            if profile.get("threads_profile_picture_url"):
                acc.avatar_url = profile.get("threads_profile_picture_url")
            acc.last_permission_check_at = now
            passed = True
            summary = f"Token 有效：@{profile.get('username', acc.handle)}（已同步资料与 28 天保活心跳）"
            detail["profile"] = profile
        except Exception as exc:
            safe_err = sanitize_error_message(str(exc))
            passed = False
            summary = f"Token 校验失败：{safe_err}"
            detail["error"] = safe_err

    elif req.test_type == "simulate_publish":
        exp = acc.oauth_token_expires_at
        exp_utc = exp.replace(tzinfo=timezone.utc) if exp.tzinfo is None else exp.astimezone(timezone.utc)
        token_ok = bool(acc.oauth_access_token and len(acc.oauth_access_token) >= 10 and exp_utc > now)
        status_ok = acc.status == "ACTIVE"
        invite_ok = acc.tester_invite_status == "已接受"
        passed = token_ok and status_ok and invite_ok
        summary = (
            f"模拟发布通过：账号 {acc.handle} 状态正常、Token 未过期、Tester 已接受邀请（未真正发帖）"
            if passed
            else f"模拟发布阻断：token_ok={token_ok}, active={status_ok}, tester_accepted={invite_ok}"
        )
        detail.update({"token_ok": token_ok, "active": status_ok, "tester_accepted": invite_ok})

    elif req.test_type == "check_quota":
        cutoff = now - timedelta(hours=24)
        used_24h = (
            db.scalar(
                select(func.count(PublishTask.id)).where(
                    PublishTask.account_id == acc.id,
                    PublishTask.status == "PUBLISHED",
                    PublishTask.published_at >= cutoff,
                )
            )
            or 0
        )
        remaining_internal = max(0, DAILY_ACCOUNT_QUOTA - used_24h)
        remaining_official = max(0, 250 - used_24h)
        passed = remaining_internal > 0
        summary = f"24 小时已发 {used_24h} 帖；系统剩余配额 {remaining_internal}/{DAILY_ACCOUNT_QUOTA}（官方上限 250）"
        detail.update(
            {
                "used_24h": used_24h,
                "remaining_internal": remaining_internal,
                "remaining_official": remaining_official,
                "reply_daily_limit": 1000,
                "delete_daily_limit": 100,
            }
        )

    log = ApiSelfTestLog(
        account_id=acc.id,
        test_type=req.test_type,
        passed=passed,
        summary=summary,
        detail=detail,
    )
    db.add(log)
    db.commit()
    db.refresh(log)
    return log


@router.get("/logs", response_model=list[ApiSelfTestLogOut])
def list_selftest_logs(
    account_id: str | None = None,
    limit: int = Query(default=20, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[ApiSelfTestLog]:
    stmt = select(ApiSelfTestLog).order_by(ApiSelfTestLog.created_at.desc())
    if account_id:
        stmt = stmt.where(ApiSelfTestLog.account_id == account_id)
    stmt = stmt.limit(limit)
    return list(db.scalars(stmt).all())
