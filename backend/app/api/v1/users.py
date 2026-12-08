"""Team member & RBAC management endpoints (/api/v1/users, admin-only)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import AuthUser, hash_password, require_roles
from app.models.user import User

router = APIRouter(prefix="/users", tags=["users-and-rbac"])


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    username: str
    display_name: str
    role: Literal["admin", "reviewer", "operator"]
    is_active: bool
    last_login_at: datetime | None = None
    created_at: datetime


class UserCreateRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=64, pattern=r"^[a-zA-Z0-9_.\-]+$")
    display_name: str = Field(..., min_length=1, max_length=128)
    role: Literal["admin", "reviewer", "operator"] = "operator"
    password: str = Field(..., min_length=8, max_length=256)


class UserUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=128)
    role: Literal["admin", "reviewer", "operator"] | None = None
    is_active: bool | None = None
    new_password: str | None = Field(default=None, min_length=8, max_length=256)


def _active_admin_count(db: Session) -> int:
    return int(
        db.scalar(
            select(func.count(User.id)).where(User.role == "admin", User.is_active.is_(True))
        )
        or 0
    )


@router.get("", response_model=list[UserOut])
def list_users(
    _admin: AuthUser = require_roles("admin"),
    db: Session = Depends(get_db),
) -> list[User]:
    """查询团队成员列表（仅管理员可访问）。"""
    return list(db.scalars(select(User).order_by(User.created_at.asc())).all())


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    req: UserCreateRequest,
    _admin: AuthUser = require_roles("admin"),
    db: Session = Depends(get_db),
) -> User:
    """新建团队成员并分配角色（admin / reviewer / operator）。"""
    uname = req.username.strip()
    existing = db.scalar(select(User).where(User.username == uname))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"用户名 '{uname}' 已存在")
    user = User(
        username=uname,
        display_name=req.display_name.strip(),
        role=req.role,
        password_hash=hash_password(req.password),
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.patch("/{user_id}", response_model=UserOut)
def update_user(
    user_id: str,
    req: UserUpdateRequest,
    _admin: AuthUser = require_roles("admin"),
    db: Session = Depends(get_db),
) -> User:
    """修改成员姓名、角色、启停状态或重置密码（禁止停用/降级最后一位管理员）。"""
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="成员不存在")

    losing_admin = user.role == "admin" and user.is_active and (
        (req.role is not None and req.role != "admin") or (req.is_active is False)
    )
    if losing_admin and _active_admin_count(db) <= 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="系统必须至少保留一位启用状态的管理员，无法降级或停用",
        )

    if req.display_name is not None:
        user.display_name = req.display_name.strip()
    if req.role is not None:
        user.role = req.role
    if req.is_active is not None:
        user.is_active = req.is_active
    if req.new_password is not None:
        user.password_hash = hash_password(req.new_password)

    db.commit()
    db.refresh(user)
    return user


@router.delete("/{user_id}")
def delete_user(
    user_id: str,
    admin: AuthUser = require_roles("admin"),
    db: Session = Depends(get_db),
) -> dict:
    """删除团队成员（禁止删除当前自己或最后一位管理员）。"""
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="成员不存在")
    if user.id == admin.id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="不能删除当前正在登录的管理员账号")
    if user.role == "admin" and user.is_active and _active_admin_count(db) <= 1:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="系统必须至少保留一位启用状态的管理员")
    db.delete(user)
    db.commit()
    return {"deleted": True, "user_id": user_id}
