"""Security primitives: PBKDF2 password hashing, signed HttpOnly RBAC sessions, and sliding-window rate limiting."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.observability import ctx_tenant_id, ctx_user_id, ctx_workspace_id
from app.core.permissions import permissions_for_role
from app.core.tenancy import (
    DEFAULT_TENANT_ID,
    DEFAULT_WORKSPACE_ID,
    bind_session_tenant,
)
from app.models.tenancy import ApiKey, Membership, Organization, UserSession
from app.models.user import User

SESSION_COOKIE_NAME = "threads_session"
CSRF_COOKIE_NAME = "threads_csrf"
PBKDF2_ITERATIONS = 260_000

_rate_lock = threading.Lock()
_rate_buckets: dict[str, deque[float]] = defaultdict(deque)


@dataclass(frozen=True)
class AuthUser:
    id: str
    username: str
    display_name: str
    role: str  # "owner" | "admin" | "reviewer" | "editor" | "operator"
    tenant_id: str = DEFAULT_TENANT_ID
    workspace_id: str = DEFAULT_WORKSPACE_ID
    permissions: frozenset[str] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        if not self.permissions:
            object.__setattr__(self, "permissions", permissions_for_role(self.role))


def hash_api_key(raw_key: str) -> str:
    """Compute SHA-256 hex digest of a raw tenant API key for safe DB storage."""
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def generate_api_key() -> tuple[str, str, str]:
    """Generate (raw_key, key_prefix, key_hash) for a new tenant API key."""
    token = secrets.token_urlsafe(32)
    raw_key = f"thk_{token}"
    return raw_key, raw_key[:12], hash_api_key(raw_key)


def reset_rate_limits() -> None:
    """Clear all in-memory rate-limit counters (used in automated tests)."""
    with _rate_lock:
        _rate_buckets.clear()


def hash_password(password: str) -> str:
    """Hash a password with PBKDF2-HMAC-SHA256 + 16-byte random salt."""
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    salt_b64 = base64.urlsafe_b64encode(salt).decode("ascii")
    dk_b64 = base64.urlsafe_b64encode(dk).decode("ascii")
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt_b64}${dk_b64}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify plaintext password against stored PBKDF2 hash in constant time."""
    if not stored_hash or not stored_hash.startswith("pbkdf2_sha256$"):
        return False
    try:
        _, iter_str, salt_b64, dk_b64 = stored_hash.split("$", 3)
        iterations = int(iter_str)
        salt = base64.urlsafe_b64decode(salt_b64.encode("ascii"))
        expected = base64.urlsafe_b64decode(dk_b64.encode("ascii"))
    except Exception:
        return False
    computed = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(computed, expected)


def _get_signing_key() -> bytes:
    raw = (settings.api_session_secret or settings.app_encryption_key or "threads-dev-session-secret").encode("utf-8")
    return hashlib.sha256(b"threads-session-v1:" + raw).digest()


def create_session_token(
    username: str,
    *,
    user_id: str = "env-admin",
    role: str = "admin",
    tenant_id: str = DEFAULT_TENANT_ID,
    workspace_id: str = DEFAULT_WORKSPACE_ID,
    now_ts: int | None = None,
) -> str:
    issued_at = int(now_ts if now_ts is not None else time.time())
    jti = secrets.token_hex(8)
    payload = f"{user_id}|{username}|{role}|{tenant_id}|{workspace_id}|{issued_at}|{jti}".encode("utf-8")
    payload_b64 = base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
    sig = hmac.new(_get_signing_key(), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{payload_b64}.{sig}"


def parse_session_token(token: str | None) -> dict[str, str | int] | None:
    if not token or "." not in token:
        return None
    parts = token.split(".", 1)
    if len(parts) != 2:
        return None
    payload_b64, sig = parts
    expected = hmac.new(_get_signing_key(), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        padded = payload_b64 + "=" * (-len(payload_b64) % 4)
        decoded = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
        fields = decoded.split("|")
        if len(fields) == 7:
            user_id, username, role, tenant_id, workspace_id, ts_str, _jti = fields
        elif len(fields) == 6:
            user_id, username, role, tenant_id, workspace_id, ts_str = fields
        elif len(fields) == 4:
            user_id, username, role, ts_str = fields
            tenant_id, workspace_id = DEFAULT_TENANT_ID, DEFAULT_WORKSPACE_ID
        elif len(fields) == 2:
            user_id, username, role, ts_str = "env-admin", fields[0], "admin", fields[1]
            tenant_id, workspace_id = DEFAULT_TENANT_ID, DEFAULT_WORKSPACE_ID
        else:
            return None
        issued_at = int(ts_str)
    except Exception:
        return None

    now_ts = int(time.time())
    ttl = max(300, int(settings.api_session_ttl_seconds or 86400))
    if issued_at > now_ts + 60 or (now_ts - issued_at) > ttl:
        return None
    return {
        "user_id": user_id,
        "username": username,
        "role": role,
        "tenant_id": tenant_id,
        "workspace_id": workspace_id,
        "issued_at": issued_at,
    }


def verify_session_token(token: str | None) -> str | None:
    parsed = parse_session_token(token)
    return str(parsed["username"]) if parsed else None


def verify_admin_credentials(username: str, password: str) -> bool:
    expected_user = (settings.api_admin_username or "admin").strip()
    expected_pass = (settings.api_admin_password or "").strip()
    if not expected_pass:
        return False
    user_ok = hmac.compare_digest(username.strip(), expected_user)
    pass_ok = hmac.compare_digest(password, expected_pass)
    return user_ok and pass_ok


def _resolve_user_membership(
    db: Session,
    *,
    user_id: str,
    default_role: str,
    requested_workspace_id: str | None,
    token_workspace_id: str | None,
) -> tuple[str, str, str]:
    """Resolve active (tenant_id, workspace_id, role) for a DB user, enforcing membership check."""
    if requested_workspace_id:
        mem = db.scalar(
            select(Membership)
            .where(
                Membership.user_id == user_id,
                Membership.workspace_id == requested_workspace_id,
                Membership.status == "ACTIVE",
            )
            .execution_options(skip_tenant_filter=True)
        )
        if mem is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="您不是该工作区成员或成员资格已停用，无权访问",
            )
        return mem.tenant_id, mem.workspace_id, mem.role

    if token_workspace_id:
        mem = db.scalar(
            select(Membership)
            .where(
                Membership.user_id == user_id,
                Membership.workspace_id == token_workspace_id,
                Membership.status == "ACTIVE",
            )
            .execution_options(skip_tenant_filter=True)
        )
        if mem is not None:
            return mem.tenant_id, mem.workspace_id, mem.role

    first_mem = db.scalar(
        select(Membership)
        .where(Membership.user_id == user_id, Membership.status == "ACTIVE")
        .order_by(Membership.created_at.asc())
        .execution_options(skip_tenant_filter=True)
    )
    if first_mem is not None:
        return first_mem.tenant_id, first_mem.workspace_id, first_mem.role

    # Legacy single-tenant user created without a membership row yet
    return DEFAULT_TENANT_ID, DEFAULT_WORKSPACE_ID, default_role


def resolve_session_user(request: Request, db: Session) -> AuthUser | None:
    """Resolve active AuthUser (with tenant_id + workspace_id) from signed cookie or X-API-Key."""
    requested_ws = (request.headers.get("X-Workspace-Id") or "").strip() or None

    cookie_token = request.cookies.get(SESSION_COOKIE_NAME)
    parsed = parse_session_token(cookie_token)
    if parsed and cookie_token:
        # Check DB revocable session table (reject explicitly revoked or expired tracked sessions)
        sess_row = db.scalar(
            select(UserSession)
            .where(UserSession.token_hash == hash_api_key(cookie_token))
            .execution_options(skip_tenant_filter=True)
        )
        if sess_row is not None:
            if sess_row.revoked_at is not None:
                return None
            exp_s = sess_row.expires_at
            if exp_s.tzinfo is None:
                exp_s = exp_s.replace(tzinfo=timezone.utc)
            if exp_s < datetime.now(timezone.utc):
                return None

        uid = str(parsed["user_id"])
        token_ws = str(parsed.get("workspace_id") or DEFAULT_WORKSPACE_ID)
        token_tid = str(parsed.get("tenant_id") or DEFAULT_TENANT_ID)
        if uid != "env-admin":
            db_user = db.get(User, uid)
            if db_user is None or not db_user.is_active:
                return None
            tid, wid, eff_role = _resolve_user_membership(
                db,
                user_id=db_user.id,
                default_role=db_user.role,
                requested_workspace_id=requested_ws,
                token_workspace_id=token_ws,
            )
            return AuthUser(
                id=db_user.id,
                username=db_user.username,
                display_name=db_user.display_name,
                role=eff_role,
                tenant_id=tid,
                workspace_id=wid,
            )
        return AuthUser(
            id="env-admin",
            username=str(parsed["username"]),
            display_name=str(parsed["username"]),
            role=str(parsed["role"]),
            tenant_id=token_tid,
            workspace_id=requested_ws or token_ws,
        )

    api_key = (request.headers.get("X-API-Key") or "").strip()
    if api_key:
        # 1. Tenant-scoped DB API key
        key_row = db.scalar(
            select(ApiKey)
            .where(ApiKey.key_hash == hash_api_key(api_key), ApiKey.revoked_at.is_(None))
            .execution_options(skip_tenant_filter=True)
        )
        if key_row is not None:
            now = datetime.now(timezone.utc)
            if key_row.expires_at is not None:
                exp = key_row.expires_at
                if exp.tzinfo is None:
                    exp = exp.replace(tzinfo=timezone.utc)
                if exp < now:
                    return None
            if requested_ws and requested_ws != key_row.workspace_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="该 API Key 仅授权访问其所属工作区，禁止跨工作区调用",
                )
            return AuthUser(
                id=f"apikey:{key_row.id}",
                username=f"apikey:{key_row.name}",
                display_name=key_row.name,
                role=key_row.role,
                tenant_id=key_row.tenant_id,
                workspace_id=key_row.workspace_id,
                permissions=permissions_for_role(key_row.role, list(key_row.scopes or []) or None),
            )

        # 2. Legacy bootstrap admin API key
        expected_secret = (settings.api_admin_password or "").strip()
        if expected_secret and hmac.compare_digest(api_key, expected_secret):
            return AuthUser(
                id="api-key",
                username="api-key",
                display_name="API Key",
                role="admin",
                tenant_id=DEFAULT_TENANT_ID,
                workspace_id=DEFAULT_WORKSPACE_ID,
            )
    return None


def resolve_local_dev_user(request: Request, db: Session) -> AuthUser:
    """Resolve active workspace/user in local-dev bypass mode (honors signed switch/register cookie)."""
    from app.models.tenancy import Workspace

    cookie_token = request.cookies.get(SESSION_COOKIE_NAME)
    parsed = parse_session_token(cookie_token)
    if parsed and cookie_token:
        ws_id = str(parsed.get("workspace_id") or "").strip()
        ws = (
            db.scalar(
                select(Workspace)
                .where(Workspace.id == ws_id, Workspace.status == "ACTIVE")
                .execution_options(skip_tenant_filter=True)
            )
            if ws_id
            else None
        )
        if ws is not None:
            uid = str(parsed.get("user_id") or "local-dev")
            if uid not in {"local-dev", "env-admin"}:
                db_user = db.get(User, uid)
                if db_user is not None and db_user.is_active:
                    return AuthUser(
                        id=db_user.id,
                        username=db_user.username,
                        display_name=db_user.display_name,
                        role=str(parsed.get("role") or "owner"),
                        tenant_id=ws.tenant_id,
                        workspace_id=ws.id,
                    )
            return AuthUser(
                id="local-dev",
                username="local-dev",
                display_name="本地运营",
                role="owner",
                tenant_id=ws.tenant_id,
                workspace_id=ws.id,
            )

    requested_ws = (request.headers.get("X-Workspace-Id") or "").strip()
    if requested_ws:
        ws = db.scalar(
            select(Workspace)
            .where(Workspace.id == requested_ws, Workspace.status == "ACTIVE")
            .execution_options(skip_tenant_filter=True)
        )
        if ws is not None:
            return AuthUser(
                id="local-dev",
                username="local-dev",
                display_name="本地运营",
                role="owner",
                tenant_id=ws.tenant_id,
                workspace_id=ws.id,
            )

    return AuthUser(
        id="local-dev",
        username="local-dev",
        display_name="本地运营",
        role="owner",
        tenant_id=DEFAULT_TENANT_ID,
        workspace_id=DEFAULT_WORKSPACE_ID,
    )


def require_auth(request: Request, db: Session = Depends(get_db)) -> AuthUser:
    """Enforce authentication & bind tenant+workspace isolation onto the request SQLAlchemy Session."""
    if not settings.api_auth_enabled:
        local_user = resolve_local_dev_user(request, db)
        bind_session_tenant(db, tenant_id=local_user.tenant_id, workspace_id=local_user.workspace_id)
        return local_user

    path = request.url.path
    if (
        path.startswith("/api/v1/auth/")
        or path.startswith("/api/v1/assets/signed/")
        or path.startswith("/api/v1/oauth/threads/data-deletion")
        or path
        in {
            "/health",
            "/api/v1/system/runtime-mode",
            "/api/v1/oauth/threads/callback",
            "/api/v1/oauth/threads/deauthorize",
            "/api/v1/billing/webhooks/stripe",
        }
    ):
        user = resolve_session_user(request, db)
        if user is not None:
            bind_session_tenant(db, tenant_id=user.tenant_id, workspace_id=user.workspace_id)
            return user
        return AuthUser(
            id="public",
            username="public",
            display_name="访客",
            role="operator",
            tenant_id=DEFAULT_TENANT_ID,
            workspace_id=DEFAULT_WORKSPACE_ID,
        )

    user = resolve_session_user(request, db)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="未登录或登录已过期，请先完成身份验证",
        )

    # Double-submit CSRF check for cookie-authenticated unsafe methods when enabled
    if (
        settings.csrf_protection_enabled
        and request.method.upper() in {"POST", "PUT", "PATCH", "DELETE"}
        and not (request.headers.get("X-API-Key") or "").strip()
        and request.cookies.get(SESSION_COOKIE_NAME)
    ):
        csrf_cookie = (request.cookies.get(CSRF_COOKIE_NAME) or "").strip()
        csrf_header = (request.headers.get("X-CSRF-Token") or "").strip()
        if not csrf_cookie or not csrf_header or not hmac.compare_digest(csrf_cookie, csrf_header):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="CSRF 校验失败：缺少或无效的 X-CSRF-Token 请求头",
            )

    bind_session_tenant(db, tenant_id=user.tenant_id, workspace_id=user.workspace_id)
    ctx_tenant_id.set(user.tenant_id)
    ctx_workspace_id.set(user.workspace_id)
    ctx_user_id.set(user.id)
    return user


def require_permissions(*required_perms: str):
    """Fine-grained resource:action RBAC dependency (checks AuthUser.permissions when API_AUTH_ENABLED=true)."""
    req_set = set(required_perms)

    def _dependency(user: AuthUser = Depends(require_auth)) -> AuthUser:
        if not settings.api_auth_enabled:
            return user
        missing = sorted(req_set - set(user.permissions))
        if missing:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"权限不足：缺少权限 {', '.join(missing)}",
            )
        return user

    return Depends(_dependency)


def require_roles(*allowed_roles: str):
    """RBAC FastAPI dependency: allows only specified roles when API_AUTH_ENABLED=true.

    Unified 2-role model:
    - admin (includes internal org founder 'owner')
    - operator (unified content operator, backward-compatible with legacy 'reviewer'/'editor')
    """
    allowed_set = set(allowed_roles)
    if "admin" in allowed_set:
        allowed_set.add("owner")
    if allowed_set & {"operator", "reviewer", "editor"}:
        allowed_set.update({"operator", "reviewer", "editor"})

    def _dependency(user: AuthUser = Depends(require_auth)) -> AuthUser:
        if not settings.api_auth_enabled:
            return user
        if user.role not in allowed_set:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"权限不足：当前角色为「{user.role}」，此操作需要 {' / '.join(sorted(allowed_set))} 权限",
            )
        return user

    return Depends(_dependency)


def resolve_effective_dry_run(requested_dry_run: bool | None, db: Session | None = None) -> bool:
    """Enforce global THREADS_PUBLISH_DRY_RUN and tenant-level dry_run_mode server-side."""
    if settings.threads_publish_dry_run:
        if requested_dry_run is False:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="系统当前处于全局演练模式（THREADS_PUBLISH_DRY_RUN=true），禁止通过请求参数强制关闭演练模式",
            )
        return True

    if db is not None and settings.api_auth_enabled:
        tid = db.info.get("tenant_id")
        if tid:
            org = db.get(Organization, tid)
            if org is not None and org.dry_run_mode:
                if requested_dry_run is False:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="当前组织已开启租户级演练模式，请由管理员在组织设置中关闭后再执行真实外部调用",
                    )
                return True

    return bool(requested_dry_run) if requested_dry_run is not None else False


def resolve_actor_name(user: AuthUser, fallback: str | None = None) -> str:
    """Return authoritative actor username from authenticated session (blocks client-side spoofing)."""
    if settings.api_auth_enabled:
        return user.username
    cleaned = (fallback or "").strip()
    return cleaned or user.username


def rate_limit(scope: str, max_requests: int, window_seconds: int = 60):
    """FastAPI dependency enforcing an in-memory sliding-window rate limit per client IP + scope."""

    def _dependency(request: Request) -> None:
        if not settings.rate_limit_enabled:
            return
        client_host = request.client.host if request.client else "unknown"
        bucket_key = f"{scope}:{client_host}"
        now = time.monotonic()
        cutoff = now - window_seconds
        with _rate_lock:
            dq = _rate_buckets[bucket_key]
            while dq and dq[0] < cutoff:
                dq.popleft()
            if len(dq) >= max_requests:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"请求过于频繁（{scope} 限流 {max_requests} 次/{window_seconds}s），请稍后再试",
                )
            dq.append(now)

    return Depends(_dependency)
