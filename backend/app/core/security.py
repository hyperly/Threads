"""Security primitives: PBKDF2 password hashing, signed HttpOnly RBAC sessions, and sliding-window rate limiting."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models.user import User

SESSION_COOKIE_NAME = "threads_session"
PBKDF2_ITERATIONS = 260_000

_rate_lock = threading.Lock()
_rate_buckets: dict[str, deque[float]] = defaultdict(deque)


@dataclass(frozen=True)
class AuthUser:
    id: str
    username: str
    display_name: str
    role: str  # "admin" | "reviewer" | "operator"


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
    now_ts: int | None = None,
) -> str:
    issued_at = int(now_ts if now_ts is not None else time.time())
    payload = f"{user_id}|{username}|{role}|{issued_at}".encode("utf-8")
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
        if len(fields) == 4:
            user_id, username, role, ts_str = fields
        elif len(fields) == 2:
            user_id, username, role, ts_str = "env-admin", fields[0], "admin", fields[1]
        else:
            return None
        issued_at = int(ts_str)
    except Exception:
        return None

    now_ts = int(time.time())
    ttl = max(300, int(settings.api_session_ttl_seconds or 86400))
    if issued_at > now_ts + 60 or (now_ts - issued_at) > ttl:
        return None
    return {"user_id": user_id, "username": username, "role": role, "issued_at": issued_at}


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


def resolve_session_user(request: Request, db: Session) -> AuthUser | None:
    """Resolve active AuthUser from signed cookie or X-API-Key, validating live DB active status & role."""
    cookie_token = request.cookies.get(SESSION_COOKIE_NAME)
    parsed = parse_session_token(cookie_token)
    if parsed:
        uid = str(parsed["user_id"])
        if uid != "env-admin":
            db_user = db.get(User, uid)
            if db_user is None or not db_user.is_active:
                return None
            return AuthUser(
                id=db_user.id,
                username=db_user.username,
                display_name=db_user.display_name,
                role=db_user.role,
            )
        return AuthUser(
            id="env-admin",
            username=str(parsed["username"]),
            display_name=str(parsed["username"]),
            role=str(parsed["role"]),
        )

    api_key = request.headers.get("X-API-Key", "")
    expected_secret = (settings.api_admin_password or "").strip()
    if api_key and expected_secret and hmac.compare_digest(api_key, expected_secret):
        return AuthUser(id="api-key", username="api-key", display_name="API Key", role="admin")
    return None


def require_auth(request: Request, db: Session = Depends(get_db)) -> AuthUser:
    """Enforce session cookie or X-API-Key authentication when API_AUTH_ENABLED=true."""
    if not settings.api_auth_enabled:
        return AuthUser(id="local-dev", username="local-dev", display_name="本地运营", role="admin")

    path = request.url.path
    if path.startswith("/api/v1/auth/") or path in {
        "/health",
        "/api/v1/system/runtime-mode",
        "/api/v1/oauth/threads/callback",
    }:
        user = resolve_session_user(request, db)
        return user or AuthUser(id="public", username="public", display_name="访客", role="operator")

    user = resolve_session_user(request, db)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="未登录或登录已过期，请先完成身份验证",
        )
    return user


def require_roles(*allowed_roles: str):
    """RBAC FastAPI dependency: allows only specified roles when API_AUTH_ENABLED=true."""
    allowed_set = set(allowed_roles)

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
