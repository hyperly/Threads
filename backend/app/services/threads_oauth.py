"""Threads OAuth 2.0 one-click connect service (CSRF state, token exchange, account upsert, dry-run mock)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.tenancy import DEFAULT_TENANT_ID, DEFAULT_WORKSPACE_ID, tenant_context
from app.models.account import Account, DEFAULT_SCHEDULE_CONFIG
from app.models.commercial import DataDeletionRequest
from app.models.market import ApiSelfTestLog, MetaAppConfig
from app.models.memory_engage import PostComment
from app.models.tenancy import OAuthState, TenantMetaApp
from app.services.threads_publisher import (
    exchange_code_for_short_token,
    exchange_short_for_long_token,
    sanitize_error_message,
    verify_threads_profile,
)

THREADS_AUTHORIZE_BASE = "https://threads.net/oauth/authorize"
OAUTH_STATE_TTL_SECONDS = 600  # 10 minutes
DEFAULT_REQUIRED_SCOPES = [
    "threads_basic",
    "threads_content_publish",
    "threads_manage_insights",
    "threads_manage_replies",
    "threads_read_replies",
]

_state_lock = threading.Lock()
_pending_nonces: dict[str, float] = {}  # nonce -> expires_at_unix


def reset_oauth_states() -> None:
    """Clear all pending OAuth nonces (used in automated tests)."""
    with _state_lock:
        _pending_nonces.clear()


def _state_signing_key() -> bytes:
    raw = (settings.api_session_secret or settings.app_encryption_key or "threads-dev-oauth-state").encode("utf-8")
    return hashlib.sha256(b"threads-oauth-state-v1:" + raw).digest()


def _prune_expired_nonces(now_ts: float) -> None:
    expired = [n for n, exp in _pending_nonces.items() if exp <= now_ts]
    for n in expired:
        _pending_nonces.pop(n, None)


def get_or_create_meta_config(db: Session) -> MetaAppConfig:
    cfg = db.get(MetaAppConfig, "default")
    if cfg is None:
        cfg = MetaAppConfig(
            id="default",
            app_name="Threads Content Core App",
            threads_app_id="",
            threads_app_secret="",
            redirect_uri="https://localhost:8443/api/v1/oauth/threads/callback",
            required_scopes=list(DEFAULT_REQUIRED_SCOPES),
        )
        db.add(cfg)
        db.commit()
        db.refresh(cfg)
    return cfg


def get_effective_meta_credentials(db: Session, tenant_id: str | None = None) -> dict:
    """Resolve Meta App credentials: Enterprise tenant BYO Meta App takes precedence over platform MetaAppConfig."""
    eff_tid = tenant_id or db.info.get("tenant_id")
    if eff_tid:
        byo = db.scalar(
            select(TenantMetaApp)
            .where(TenantMetaApp.tenant_id == eff_tid, TenantMetaApp.is_active.is_(True))
            .execution_options(skip_tenant_filter=True)
        )
        if byo is not None and (byo.threads_app_id or "").strip():
            return {
                "source": "tenant_byo",
                "app_name": byo.app_name,
                "threads_app_id": byo.threads_app_id.strip(),
                "threads_app_secret": byo.threads_app_secret.strip(),
                "redirect_uri": byo.redirect_uri.strip(),
                "required_scopes": list(byo.required_scopes or DEFAULT_REQUIRED_SCOPES),
            }
    cfg = get_or_create_meta_config(db)
    return {
        "source": "platform",
        "app_name": cfg.app_name,
        "threads_app_id": (cfg.threads_app_id or "").strip(),
        "threads_app_secret": (cfg.threads_app_secret or "").strip(),
        "redirect_uri": (cfg.redirect_uri or "").strip(),
        "required_scopes": list(cfg.required_scopes or DEFAULT_REQUIRED_SCOPES),
    }


def _b64url_decode(val: str) -> bytes:
    padded = val + "=" * (-len(val) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def verify_meta_signed_request(signed_request: str, app_secret: str) -> dict:
    """Verify official Meta `signed_request` (HMAC-SHA256) used by Deauthorize & Data Deletion callbacks."""
    if not signed_request or "." not in signed_request:
        raise ValueError("无效的 signed_request 格式")
    if not app_secret.strip():
        raise ValueError("未配置 Meta App Secret，无法校验回调签名")
    encoded_sig, encoded_payload = signed_request.split(".", 1)
    try:
        sig = _b64url_decode(encoded_sig)
        payload_bytes = _b64url_decode(encoded_payload)
        data = json.loads(payload_bytes.decode("utf-8"))
    except Exception as exc:
        raise ValueError("signed_request 解码失败") from exc

    expected_sig = hmac.new(app_secret.encode("utf-8"), encoded_payload.encode("ascii"), hashlib.sha256).digest()
    if not hmac.compare_digest(sig, expected_sig):
        raise ValueError("signed_request HMAC-SHA256 签名校验失败")
    return data


def handle_meta_deauthorize(db: Session, *, signed_request: str) -> dict:
    """§2.8: Process Meta Deauthorize Callback — disconnect matching Threads accounts & wipe tokens."""
    creds = get_effective_meta_credentials(db)
    payload = verify_meta_signed_request(signed_request, creds["threads_app_secret"])
    threads_uid = str(payload.get("user_id") or "").strip()
    if not threads_uid:
        raise ValueError("signed_request 缺少 user_id")

    accounts = list(
        db.scalars(
            select(Account)
            .where(Account.threads_user_id == threads_uid)
            .execution_options(skip_tenant_filter=True)
        ).all()
    )
    prev_guard = db.info.get("skip_tenant_write_guard", False)
    db.info["skip_tenant_write_guard"] = True
    try:
        for acc in accounts:
            acc.status = "DISCONNECTED"
            acc.oauth_access_token = ""
        db.commit()
    finally:
        db.info["skip_tenant_write_guard"] = prev_guard

    return {"deauthorized": True, "threads_user_id": threads_uid, "disconnected_accounts": len(accounts)}


def handle_meta_data_deletion(db: Session, *, signed_request: str) -> dict:
    """§2.8: Process Meta Data Deletion Callback — scrub OAuth tokens & PII comments, return confirmation_code."""
    creds = get_effective_meta_credentials(db)
    payload = verify_meta_signed_request(signed_request, creds["threads_app_secret"])
    threads_uid = str(payload.get("user_id") or "").strip()
    if not threads_uid:
        raise ValueError("signed_request 缺少 user_id")

    code = f"del_{secrets.token_hex(12)}"
    accounts = list(
        db.scalars(
            select(Account)
            .where(Account.threads_user_id == threads_uid)
            .execution_options(skip_tenant_filter=True)
        ).all()
    )
    acct_ids = [a.id for a in accounts]
    scrubbed_comments = 0

    prev_guard = db.info.get("skip_tenant_write_guard", False)
    db.info["skip_tenant_write_guard"] = True
    try:
        for acc in accounts:
            acc.status = "DISCONNECTED"
            acc.oauth_access_token = ""
            acc.avatar_url = None
        if acct_ids:
            comments = list(
                db.scalars(
                    select(PostComment)
                    .where(PostComment.account_id.in_(acct_ids))
                    .execution_options(skip_tenant_filter=True)
                ).all()
            )
            for c in comments:
                c.author_username = "[deleted]"
                c.comment_text = "[deleted per Meta data deletion request]"
                scrubbed_comments += 1

        rec = DataDeletionRequest(
            confirmation_code=code,
            threads_user_id=threads_uid,
            status="COMPLETED",
            summary=f"Disconnected {len(accounts)} account(s) and scrubbed {scrubbed_comments} comment record(s).",
            detail={"disconnected_accounts": len(accounts), "scrubbed_comments": scrubbed_comments},
        )
        db.add(rec)
        db.commit()
    finally:
        db.info["skip_tenant_write_guard"] = prev_guard

    base = (settings.public_api_base_url or settings.frontend_base_url or "http://localhost:8001").rstrip("/")
    return {
        "url": f"{base}/api/v1/oauth/threads/data-deletion/{code}",
        "confirmation_code": code,
        "status": "COMPLETED",
    }


def get_oauth_preflight(db: Session) -> dict:
    """Check whether Meta App credentials (tenant BYO or platform) and HTTPS callback are ready."""
    cfg = get_effective_meta_credentials(db)
    app_id = cfg["threads_app_id"]
    app_secret = cfg["threads_app_secret"]
    redirect_uri = cfg["redirect_uri"]
    scopes = cfg["required_scopes"]

    app_id_ok = bool(app_id)
    app_secret_ok = bool(app_secret)
    redirect_https = redirect_uri.lower().startswith("https://")

    missing: list[str] = []
    if not app_id_ok:
        missing.append("Threads App ID")
    if not app_secret_ok:
        missing.append("Threads App Secret")
    if not redirect_uri:
        missing.append("OAuth 回调地址 (redirect_uri)")
    elif not redirect_https:
        missing.append("OAuth 回调地址必须为 HTTPS（Meta 强制要求）")

    return {
        "app_name": cfg["app_name"],
        "app_id_configured": app_id_ok,
        "app_secret_configured": app_secret_ok,
        "redirect_uri": redirect_uri,
        "redirect_uri_is_https": redirect_https,
        "required_scopes": scopes,
        "dry_run_mode": bool(settings.threads_publish_dry_run),
        "ready_for_live_oauth": len(missing) == 0,
        "missing_items": missing,
    }


def create_oauth_state(payload: dict, *, db: Session | None = None) -> tuple[str, int]:
    """Create a signed, single-use, 10-minute-TTL OAuth state token (persisted in DB `oauth_states` when db provided)."""
    now_ts = time.time()
    nonce = secrets.token_urlsafe(16)
    exp_ts = int(now_ts) + OAUTH_STATE_TTL_SECONDS
    tid = (db.info.get("tenant_id") if db is not None else None) or payload.get("tenant_id") or DEFAULT_TENANT_ID
    wid = (db.info.get("workspace_id") if db is not None else None) or payload.get("workspace_id") or DEFAULT_WORKSPACE_ID

    envelope = {
        **payload,
        "tenant_id": tid,
        "workspace_id": wid,
        "nonce": nonce,
        "exp": exp_ts,
    }
    raw_bytes = json.dumps(envelope, separators=(",", ":"), sort_keys=True).encode("utf-8")
    body_b64 = base64.urlsafe_b64encode(raw_bytes).decode("ascii").rstrip("=")
    sig = hmac.new(_state_signing_key(), body_b64.encode("ascii"), hashlib.sha256).hexdigest()
    state_token = f"{body_b64}.{sig}"

    with _state_lock:
        _prune_expired_nonces(now_ts)
        _pending_nonces[nonce] = float(exp_ts)

    if db is not None:
        db.add(
            OAuthState(
                state=nonce,
                tenant_id=tid,
                workspace_id=wid,
                initiated_by=str(payload.get("initiated_by") or "admin"),
                payload=envelope,
                expires_at=datetime.fromtimestamp(exp_ts, tz=timezone.utc),
            )
        )
        db.commit()

    return state_token, OAUTH_STATE_TTL_SECONDS


def consume_oauth_state(state_token: str, *, db: Session | None = None) -> dict:
    """Validate HMAC signature, TTL, and single-use nonce (DB `oauth_states` across replicas + in-memory fallback)."""
    if not state_token or "." not in state_token:
        raise ValueError("无效的 OAuth state 参数")

    body_b64, sig = state_token.split(".", 1)
    expected_sig = hmac.new(_state_signing_key(), body_b64.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        raise ValueError("OAuth state 签名校验失败，请重新发起授权")

    try:
        padded = body_b64 + "=" * (-len(body_b64) % 4)
        envelope = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
    except Exception as exc:
        raise ValueError("OAuth state 解析失败") from exc

    now_ts = time.time()
    exp = int(envelope.get("exp") or 0)
    nonce = str(envelope.get("nonce") or "")
    if not nonce or exp <= now_ts:
        raise ValueError("OAuth 授权会话已超时（超过 10 分钟），请重新点击绑定")

    if db is not None:
        row = db.scalar(
            select(OAuthState)
            .where(OAuthState.state == nonce)
            .execution_options(skip_tenant_filter=True)
        )
        if row is not None:
            if row.used_at is not None:
                raise ValueError("OAuth state 已被使用或已失效，请重新发起授权")
            prev_guard = db.info.get("skip_tenant_write_guard", False)
            db.info["skip_tenant_write_guard"] = True
            try:
                row.used_at = datetime.now(timezone.utc)
                db.commit()
            finally:
                db.info["skip_tenant_write_guard"] = prev_guard
            with _state_lock:
                _pending_nonces.pop(nonce, None)
            return envelope

    with _state_lock:
        _prune_expired_nonces(now_ts)
        if nonce not in _pending_nonces:
            raise ValueError("OAuth state 已被使用或已失效，请重新发起授权")
        _pending_nonces.pop(nonce, None)

    return envelope


def build_threads_authorize_url(
    db: Session,
    *,
    initiated_by: str,
    account_id: str | None = None,
    brand_id: str | None = None,
    role: str = "日常号",
    timezone_str: str = "America/New_York",
    schedule_config: dict | None = None,
) -> dict:
    """Validate Meta App readiness and generate official Threads OAuth authorization URL."""
    preflight = get_oauth_preflight(db)
    if not preflight["ready_for_live_oauth"]:
        missing_str = "、".join(preflight["missing_items"])
        raise ValueError(f"Meta 应用凭据未就绪，请先前往「集成与诊断」补齐：{missing_str}")

    creds = get_effective_meta_credentials(db)
    scopes = list(creds["required_scopes"] or DEFAULT_REQUIRED_SCOPES)

    state, ttl = create_oauth_state(
        {
            "initiated_by": initiated_by,
            "account_id": account_id or "",
            "brand_id": brand_id or "",
            "role": role,
            "timezone": timezone_str,
            "schedule_config": schedule_config or dict(DEFAULT_SCHEDULE_CONFIG),
        },
        db=db,
    )

    params = urlencode(
        {
            "client_id": creds["threads_app_id"],
            "redirect_uri": creds["redirect_uri"],
            "scope": ",".join(scopes),
            "response_type": "code",
            "state": state,
        }
    )
    authorize_url = f"{THREADS_AUTHORIZE_BASE}?{params}"
    return {
        "authorize_url": authorize_url,
        "state": state,
        "expires_in_seconds": ttl,
        "redirect_uri": creds["redirect_uri"],
        "scopes": scopes,
    }


def _upsert_authorized_account(
    db: Session,
    *,
    handle: str,
    display_name: str,
    avatar_url: str | None,
    access_token: str,
    expires_in_seconds: int,
    account_id: str | None,
    brand_id: str | None,
    role: str,
    timezone_str: str,
    schedule_config: dict | None,
    source_label: str,
    threads_user_id: str | None = None,
) -> tuple[Account, bool]:
    now = datetime.now(timezone.utc)
    clean_handle = handle.strip().lstrip("@")
    if not clean_handle:
        raise ValueError("授权账号缺少有效 username/handle")

    expires_at = now + timedelta(seconds=max(3600, int(expires_in_seconds)))
    existing: Account | None = None
    if account_id:
        existing = db.get(Account, account_id)
    if existing is None:
        existing = db.scalar(select(Account).where(Account.handle == clean_handle))

    created = False
    if existing is not None:
        existing.handle = clean_handle
        if threads_user_id:
            existing.threads_user_id = threads_user_id
        if display_name:
            existing.display_name = display_name
        if avatar_url:
            existing.avatar_url = avatar_url
        existing.oauth_access_token = access_token
        existing.oauth_token_expires_at = expires_at
        existing.status = "ACTIVE"
        existing.tester_invite_status = "已接受"
        existing.last_permission_check_at = now
        if brand_id:
            existing.brand_id = brand_id
        if timezone_str:
            existing.timezone = timezone_str
        if schedule_config:
            existing.schedule_config = dict(schedule_config)
        acc = existing
    else:
        created = True
        acc = Account(
            handle=clean_handle,
            threads_user_id=threads_user_id,
            display_name=display_name or clean_handle,
            avatar_url=avatar_url,
            oauth_access_token=access_token,
            oauth_token_expires_at=expires_at,
            status="ACTIVE",
            role=role or "日常号",
            tester_invite_status="已接受",
            timezone=timezone_str or "America/New_York",
            schedule_config=dict(schedule_config or DEFAULT_SCHEDULE_CONFIG),
            brand_id=brand_id or None,
            last_permission_check_at=now,
        )
        db.add(acc)
        db.flush()

    days_valid = max(1, int(expires_in_seconds // 86400))
    db.add(
        ApiSelfTestLog(
            account_id=acc.id,
            test_type="oauth_connect",
            passed=True,
            summary=f"{source_label}：@{acc.handle} {'新增绑定' if created else '重新授权续期'}成功（有效期约 {days_valid} 天）",
            detail={
                "handle": acc.handle,
                "mode": "created" if created else "updated",
                "days_valid": days_valid,
            },
        )
    )
    db.commit()
    db.refresh(acc)
    return acc, created


def complete_threads_oauth_callback(
    db: Session,
    *,
    code: str,
    state: str,
    http_client: httpx.Client | None = None,
) -> tuple[Account, bool]:
    """Verify state, exchange OAuth code -> short token -> 60d long token -> /me profile -> upsert Account in tenant workspace."""
    envelope = consume_oauth_state(state, db=db)
    tid = str(envelope.get("tenant_id") or DEFAULT_TENANT_ID)
    wid = str(envelope.get("workspace_id") or DEFAULT_WORKSPACE_ID)
    creds = get_effective_meta_credentials(db, tenant_id=tid)
    app_id = creds["threads_app_id"]
    app_secret = creds["threads_app_secret"]
    redirect_uri = creds["redirect_uri"]

    if not app_id or not app_secret or not redirect_uri:
        raise ValueError("Meta 应用凭据缺失，无法完成 OAuth 换取")

    # Meta occasionally appends '#_' to authorization code in browser redirects
    clean_code = code.strip().rstrip("#_")
    if not clean_code:
        raise ValueError("回调缺少授权码 (code)")

    try:
        short_data = exchange_code_for_short_token(
            clean_code,
            app_id=app_id,
            app_secret=app_secret,
            redirect_uri=redirect_uri,
            http_client=http_client,
        )
        short_token = str(short_data.get("access_token") or "").strip()
        if not short_token:
            raise RuntimeError("Threads OAuth 未返回短期 access_token")

        long_token, expires_in = exchange_short_for_long_token(
            short_token,
            app_secret=app_secret,
            http_client=http_client,
        )
        profile = verify_threads_profile(long_token, http_client=http_client)
    except Exception as exc:
        raise RuntimeError(sanitize_error_message(str(exc))) from exc

    handle = str(profile.get("username") or "").strip()
    display_name = str(profile.get("name") or handle).strip()
    avatar_url = profile.get("threads_profile_picture_url")
    threads_uid = str(profile.get("id") or "").strip() or None

    with tenant_context(db, tenant_id=tid, workspace_id=wid):
        return _upsert_authorized_account(
            db,
            handle=handle,
            display_name=display_name,
            avatar_url=str(avatar_url) if avatar_url else None,
            access_token=long_token,
            expires_in_seconds=expires_in,
            account_id=envelope.get("account_id") or None,
            brand_id=envelope.get("brand_id") or None,
            role=str(envelope.get("role") or "日常号"),
            timezone_str=str(envelope.get("timezone") or "America/New_York"),
            schedule_config=envelope.get("schedule_config"),
            source_label="OAuth 官方授权",
            threads_user_id=threads_uid,
        )


def complete_mock_oauth_connect(
    db: Session,
    *,
    handle: str,
    display_name: str | None = None,
    account_id: str | None = None,
    brand_id: str | None = None,
    role: str = "日常号",
    timezone_str: str = "America/New_York",
    schedule_config: dict | None = None,
) -> tuple[Account, bool]:
    """Dry-run local simulator for the OAuth connect wizard (blocked when THREADS_PUBLISH_DRY_RUN=false)."""
    if not settings.threads_publish_dry_run:
        raise PermissionError("当前处于真实发布模式，不允许使用演练模拟 OAuth 绑定")

    clean_handle = handle.strip().lstrip("@")
    if not clean_handle:
        raise ValueError("请输入模拟绑定的 Threads handle")

    mock_token = f"TH_DRYRUN_OAUTH_{secrets.token_hex(16)}"
    return _upsert_authorized_account(
        db,
        handle=clean_handle,
        display_name=(display_name or "").strip() or clean_handle,
        avatar_url=None,
        access_token=mock_token,
        expires_in_seconds=60 * 86400,
        account_id=account_id,
        brand_id=brand_id,
        role=role,
        timezone_str=timezone_str,
        schedule_config=schedule_config,
        source_label="OAuth 演练模拟授权",
    )
