"""Team member & RBAC management endpoints (/api/v1/users, admin-only)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import AuthUser, hash_password, require_roles
from app.models.tenancy import Membership
from app.models.user import User
from app.services.audit_service import record_audit_event

router = APIRouter(prefix="/users", tags=["users-and-rbac"])


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    username: str
    display_name: str
    role: Literal["owner", "admin", "reviewer", "editor", "operator"]
    is_active: bool
    last_login_at: datetime | None = None
    created_at: datetime


class UserCreateRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=64, pattern=r"^[a-zA-Z0-9_.\-]+$")
    display_name: str = Field(..., min_length=1, max_length=128)
    role: Literal["owner", "admin", "reviewer", "editor", "operator"] = "operator"
    password: str = Field(..., min_length=8, max_length=256)


class UserUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=128)
    role: Literal["owner", "admin", "reviewer", "editor", "operator"] | None = None
    is_active: bool | None = None
    new_password: str | None = Field(default=None, min_length=8, max_length=256)


def _workspace_member_user_ids(db: Session, workspace_id: str) -> list[str]:
    return list(
        db.scalars(select(Membership.user_id).where(Membership.workspace_id == workspace_id)).all()
    )


def _active_admin_count(db: Session, workspace_id: str) -> int:
    member_ids = _workspace_member_user_ids(db, workspace_id)
    if not member_ids:
        return int(
            db.scalar(
                select(func.count(User.id)).where(User.role == "admin", User.is_active.is_(True))
            )
            or 0
        )
    return int(
        db.scalar(
            select(func.count(Membership.id))
            .join(User, User.id == Membership.user_id)
            .where(
                Membership.workspace_id == workspace_id,
                Membership.status == "ACTIVE",
                Membership.role.in_(("owner", "admin")),
                User.is_active.is_(True),
            )
        )
        or 0
    )


@router.get("", response_model=list[UserOut])
def list_users(
    admin: AuthUser = require_roles("admin"),
    db: Session = Depends(get_db),
) -> list[User]:
    """查询当前工作区团队成员列表（仅管理员可访问，跨租户完全隔离）。"""
    member_ids = _workspace_member_user_ids(db, admin.workspace_id)
    if not member_ids:
        # Backward compatibility when running in legacy single-tenant test mode without memberships
        if admin.id == "local-dev":
            return list(db.scalars(select(User).order_by(User.created_at.asc())).all())
        return []
    return list(
        db.scalars(
            select(User).where(User.id.in_(member_ids)).order_by(User.created_at.asc())
        ).all()
    )


def _active_owner_count(db: Session, workspace_id: str) -> int:
    return int(
        db.scalar(
            select(func.count(Membership.id))
            .join(User, User.id == Membership.user_id)
            .where(
                Membership.workspace_id == workspace_id,
                Membership.status == "ACTIVE",
                Membership.role == "owner",
                User.is_active.is_(True),
            )
        )
        or 0
    )


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    req: UserCreateRequest,
    request: Request,
    admin: AuthUser = require_roles("admin"),
    db: Session = Depends(get_db),
) -> User:
    """新建团队成员并自动加入当前工作区（owner 仅可由 owner 授予）。"""
    if req.role == "owner" and admin.role != "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="权限不足：仅工作区所有者（owner）可创建或授予 owner 角色",
        )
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
    db.flush()
    db.add(
        Membership(
            tenant_id=admin.tenant_id,
            workspace_id=admin.workspace_id,
            user_id=user.id,
            role=req.role,
            status="ACTIVE",
        )
    )
    record_audit_event(
        db,
        actor=admin,
        action="member.create",
        resource_type="user",
        resource_id=user.id,
        summary=f"创建成员 @{user.username}（角色：{req.role}）",
        after={"username": user.username, "role": req.role},
        request=request,
    )
    db.commit()
    db.refresh(user)
    return user


@router.patch("/{user_id}", response_model=UserOut)
def update_user(
    user_id: str,
    req: UserUpdateRequest,
    request: Request,
    admin: AuthUser = require_roles("admin"),
    db: Session = Depends(get_db),
) -> User:
    """修改当前工作区成员姓名、角色、启停状态或重置密码（含 Owner 保护与跨工作区隔离）。"""
    mem = db.scalar(
        select(Membership).where(
            Membership.user_id == user_id,
            Membership.workspace_id == admin.workspace_id,
        )
    )
    user = db.get(User, user_id)
    if user is None or (mem is None and admin.id != "local-dev"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="成员不存在")

    target_role = mem.role if mem is not None else user.role

    # Owner protection (§2.5.3 footnote 1): Admin cannot modify Owner or promote anyone to Owner
    if admin.role != "owner":
        if target_role == "owner":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="权限不足：管理员（admin）不可修改所有者（owner）的账号或角色",
            )
        if req.role == "owner":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="权限不足：管理员（admin）不可将任何成员提升为所有者（owner）",
            )

    # Last owner guard (§2.5.4)
    losing_owner = target_role == "owner" and user.is_active and (
        (req.role is not None and req.role != "owner") or (req.is_active is False)
    )
    if losing_owner and _active_owner_count(db, admin.workspace_id) <= 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="工作区必须至少保留一位启用状态的所有者（owner），无法降级或停用",
        )

    losing_admin = target_role in {"owner", "admin"} and user.is_active and (
        (req.role is not None and req.role not in {"owner", "admin"}) or (req.is_active is False)
    )
    if losing_admin and _active_admin_count(db, admin.workspace_id) <= 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="系统必须至少保留一位启用状态的管理员，无法降级或停用",
        )

    before_snap = {"display_name": user.display_name, "role": target_role, "is_active": user.is_active}
    if req.display_name is not None:
        user.display_name = req.display_name.strip()
    if req.role is not None:
        user.role = req.role
        if mem is not None:
            mem.role = req.role
    if req.is_active is not None:
        user.is_active = req.is_active
        if mem is not None:
            mem.status = "ACTIVE" if req.is_active else "SUSPENDED"
    if req.new_password is not None:
        user.password_hash = hash_password(req.new_password)

    record_audit_event(
        db,
        actor=admin,
        action="member.update_role" if req.role is not None else "member.update",
        resource_type="user",
        resource_id=user.id,
        summary=f"更新成员 @{user.username} 配置",
        before=before_snap,
        after={
            "display_name": user.display_name,
            "role": mem.role if mem is not None else user.role,
            "is_active": user.is_active,
            "password": "changed" if req.new_password is not None else None,
        },
        request=request,
    )
    db.commit()
    db.refresh(user)
    return user


@router.delete("/{user_id}")
def delete_user(
    user_id: str,
    request: Request,
    admin: AuthUser = require_roles("admin"),
    db: Session = Depends(get_db),
) -> dict:
    """删除当前工作区团队成员（含 Owner 保护，禁止越权删除或删除最后一位管理员）。"""
    mem = db.scalar(
        select(Membership).where(
            Membership.user_id == user_id,
            Membership.workspace_id == admin.workspace_id,
        )
    )
    user = db.get(User, user_id)
    if user is None or (mem is None and admin.id != "local-dev"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="成员不存在")
    target_role = mem.role if mem is not None else user.role
    if admin.role != "owner" and target_role == "owner":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="管理员（admin）不可移除所有者（owner）")
    if user.id == admin.id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="不能删除当前正在登录的管理员账号")
    if target_role == "owner" and user.is_active and _active_owner_count(db, admin.workspace_id) <= 1:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="工作区必须至少保留一位启用状态的所有者（owner）")
    if target_role in {"owner", "admin"} and user.is_active and _active_admin_count(db, admin.workspace_id) <= 1:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="系统必须至少保留一位启用状态的管理员")

    uname = user.username
    db.delete(user)
    record_audit_event(
        db,
        actor=admin,
        action="member.remove",
        resource_type="user",
        resource_id=user_id,
        summary=f"移除成员 @{uname}（原角色：{target_role}）",
        before={"username": uname, "role": target_role},
        request=request,
    )
    db.commit()
    return {"deleted": True, "user_id": user_id}
