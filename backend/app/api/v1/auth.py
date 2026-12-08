"""Multi-user RBAC session authentication endpoints (SEC-01)."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import (
    SESSION_COOKIE_NAME,
    create_session_token,
    hash_password,
    rate_limit,
    resolve_session_user,
    verify_admin_credentials,
    verify_password,
)
from app.models.user import User

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=256)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=256)
    new_password: str = Field(..., min_length=8, max_length=256)


def _issue_session_cookie(response: Response, *, user_id: str, username: str, role: str) -> None:
    token = create_session_token(username, user_id=user_id, role=role)
    is_prod = (settings.environment or "").strip().lower() not in {"development", "dev", "test", "testing", "local"}
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=is_prod,
        samesite="lax",
        max_age=max(300, int(settings.api_session_ttl_seconds or 86400)),
        path="/",
    )


@router.get("/me")
def get_auth_status(request: Request, db: Session = Depends(get_db)) -> dict:
    """Return current authentication requirement & active RBAC user profile."""
    if not settings.api_auth_enabled:
        return {
            "auth_enabled": False,
            "authenticated": True,
            "user_id": "local-dev",
            "username": "local-dev",
            "display_name": "本地运营",
            "role": "admin",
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
        }
    return {
        "auth_enabled": True,
        "authenticated": True,
        "user_id": user.id,
        "username": user.username,
        "display_name": user.display_name,
        "role": user.role,
    }


@router.post("/login", dependencies=[rate_limit("auth_login", max_requests=10, window_seconds=60)])
def login(req: LoginRequest, response: Response, db: Session = Depends(get_db)) -> dict:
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
        db.commit()
        _issue_session_cookie(response, user_id=db_user.id, username=db_user.username, role=db_user.role)
        return {
            "authenticated": True,
            "user_id": db_user.id,
            "username": db_user.username,
            "display_name": db_user.display_name,
            "role": db_user.role,
            "auth_enabled": True,
        }

    # Fallback: env bootstrap admin (auto-creates DB admin row on first login)
    if verify_admin_credentials(uname, req.password):
        admin_user = User(
            username=uname,
            display_name="系统管理员",
            role="admin",
            password_hash=hash_password(req.password),
            is_active=True,
            last_login_at=datetime.now(timezone.utc),
        )
        db.add(admin_user)
        db.commit()
        db.refresh(admin_user)
        _issue_session_cookie(response, user_id=admin_user.id, username=admin_user.username, role=admin_user.role)
        return {
            "authenticated": True,
            "user_id": admin_user.id,
            "username": admin_user.username,
            "display_name": admin_user.display_name,
            "role": admin_user.role,
            "auth_enabled": True,
        }

    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户名或密码错误")


@router.post("/logout")
def logout(response: Response) -> dict:
    """Clear the HttpOnly session cookie."""
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"authenticated": False}


@router.post("/change-password")
def change_own_password(
    req: ChangePasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    """Allow the currently authenticated DB user to update their own password."""
    user = resolve_session_user(request, db)
    if user is None or user.id in {"local-dev", "env-admin", "api-key", "public"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="当前未以数据库账号登录，无法修改密码")
    db_user = db.get(User, user.id)
    if db_user is None or not db_user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="账号不可用")
    if not verify_password(req.current_password, db_user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="当前密码不正确")
    db_user.password_hash = hash_password(req.new_password)
    db.commit()
    return {"updated": True}
