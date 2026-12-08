import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import AuthUser, require_roles, resolve_actor_name
from app.models.account import Account, DEFAULT_SCHEDULE_CONFIG, Persona
from app.models.brand import Brand, BrandVersion
from app.models.candidate import Candidate
from app.models.market import ApiSelfTestLog, MarketPack
from app.models.publish import PublishTask
from app.schemas.brand import (
    BrandCreate,
    BrandOut,
    BrandUpdate,
    BrandVersionOut,
    MarketPackOut,
    MarketPackUpsert,
)
from app.schemas.persona import PersonaCreate, PersonaOut
from app.services.billing import enforce_workspace_quota
from app.services.threads_publisher import (
    refresh_token_if_needed,
    sanitize_error_message,
    verify_threads_profile,
)

router = APIRouter(tags=["brands-personas-accounts"])


def _mask_token(token: str) -> str:
    t = (token or "").strip()
    if not t:
        return "(empty)"
    if len(t) <= 12:
        return f"{t[:3]}***{t[-2:]}"
    return f"{t[:6]}...{t[-6:]}"


def _expires_in_days(expires_at: datetime) -> int:
    dt = expires_at.replace(tzinfo=timezone.utc) if expires_at.tzinfo is None else expires_at.astimezone(timezone.utc)
    delta = dt - datetime.now(timezone.utc)
    return max(0, int(delta.total_seconds() // 86400))


_HHMM_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def _parse_hhmm_minutes(val: str) -> int:
    m = _HHMM_RE.match(val.strip())
    if not m:
        raise ValueError(f"时间格式必须为 HH:MM（24小时制），收到: '{val}'")
    return int(m.group(1)) * 60 + int(m.group(2))


def _validate_iana_timezone(tz: str) -> str:
    cleaned = tz.strip()
    try:
        ZoneInfo(cleaned)
    except Exception as exc:
        raise ValueError(f"无效的 IANA 时区: '{cleaned}'（示例：America/New_York, America/Los_Angeles）") from exc
    return cleaned


class ScheduleConfig(BaseModel):
    posts_per_day: int = Field(default=1, ge=1, le=10)
    window_start: str = Field(default="19:00")
    window_end: str = Field(default="21:00")
    randomize_in_window: bool = Field(default=True)

    @model_validator(mode="after")
    def validate_window(self) -> "ScheduleConfig":
        start_min = _parse_hhmm_minutes(self.window_start)
        end_min = _parse_hhmm_minutes(self.window_end)
        if end_min - start_min < 15:
            raise ValueError("发布时间窗结束时间必须晚于开始时间，且窗口宽度至少 15 分钟")
        return self


def _normalize_schedule_config(raw: dict | None) -> ScheduleConfig:
    merged = {**DEFAULT_SCHEDULE_CONFIG, **(raw or {})}
    return ScheduleConfig.model_validate(merged)


class AccountOut(BaseModel):
    id: str
    handle: str
    display_name: str
    avatar_url: str | None = None
    status: str
    role: str = "日常号"
    tester_invite_status: str = "已接受"
    timezone: str = "America/New_York"
    schedule_config: ScheduleConfig = Field(default_factory=ScheduleConfig)
    brand_id: str | None = None
    last_permission_check_at: datetime | None = None
    token_masked: str
    token_expires_in_days: int
    oauth_token_expires_at: datetime
    created_at: datetime


def _to_account_out(acc: Account) -> AccountOut:
    return AccountOut(
        id=acc.id,
        handle=acc.handle,
        display_name=acc.display_name,
        avatar_url=acc.avatar_url,
        status=acc.status,
        role=acc.role,
        tester_invite_status=acc.tester_invite_status,
        timezone=acc.timezone,
        schedule_config=_normalize_schedule_config(acc.schedule_config),
        brand_id=acc.brand_id,
        last_permission_check_at=acc.last_permission_check_at,
        token_masked=_mask_token(acc.oauth_access_token),
        token_expires_in_days=_expires_in_days(acc.oauth_token_expires_at),
        oauth_token_expires_at=acc.oauth_token_expires_at,
        created_at=acc.created_at,
    )


class AccountCreate(BaseModel):
    handle: str = Field(..., min_length=2, max_length=64)
    display_name: str = Field(..., min_length=1, max_length=128)
    oauth_access_token: str = Field(..., min_length=10, description="Threads OAuth Access Token（必填）")
    verify_before_save: bool = Field(default=True, description="保存前调用 Threads /v1.0/me 校验 Token 有效性")
    role: Literal["日常号", "PR号"] = "日常号"
    tester_invite_status: Literal["未邀请", "已邀请", "已接受"] = "已接受"
    timezone: str = "America/New_York"
    schedule_config: ScheduleConfig = Field(default_factory=ScheduleConfig)
    brand_id: str | None = None

    @field_validator("oauth_access_token")
    @classmethod
    def token_must_not_be_blank(cls, v: str) -> str:
        stripped = v.strip()
        if len(stripped) < 10:
            raise ValueError("Threads OAuth Token 为必填项且长度不能少于 10 位")
        return stripped

    @field_validator("timezone")
    @classmethod
    def timezone_must_be_valid(cls, v: str) -> str:
        return _validate_iana_timezone(v)


class AccountUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=128)
    status: Literal["ACTIVE", "SUSPENDED", "CHALLENGE"] | None = None
    role: Literal["日常号", "PR号"] | None = None
    tester_invite_status: Literal["未邀请", "已邀请", "已接受"] | None = None
    timezone: str | None = None
    schedule_config: ScheduleConfig | None = None
    brand_id: str | None = None
    oauth_access_token: str | None = Field(default=None, min_length=10)
    verify_before_save: bool = Field(default=True)

    @field_validator("oauth_access_token")
    @classmethod
    def optional_token_valid(cls, v: str | None) -> str | None:
        if v is None:
            return None
        stripped = v.strip()
        if len(stripped) < 10:
            raise ValueError("新 Threads OAuth Token 长度不能少于 10 位")
        return stripped

    @field_validator("timezone")
    @classmethod
    def optional_timezone_valid(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _validate_iana_timezone(v)


def _brand_snapshot(brand: Brand) -> dict:
    return BrandOut.model_validate(brand).model_dump(mode="json")


def _resolve_brand(db: Session, brand_ref: str) -> Brand | None:
    """Resolve a brand within the current workspace by internal brand_id or workspace slug."""
    return db.scalar(select(Brand).where(or_(Brand.brand_id == brand_ref, Brand.slug == brand_ref)))


@router.get("/brands", response_model=list[BrandOut])
def list_brands(db: Session = Depends(get_db)) -> list[Brand]:
    return list(db.scalars(select(Brand).order_by(Brand.brand_id.asc())).all())


@router.get("/brands/{brand_id}", response_model=BrandOut)
def get_brand(brand_id: str, db: Session = Depends(get_db)) -> Brand:
    brand = _resolve_brand(db, brand_id)
    if brand is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Brand '{brand_id}' not found")
    return brand


@router.post("/brands", response_model=BrandOut, status_code=status.HTTP_201_CREATED)
def create_brand(
    req: BrandCreate,
    db: Session = Depends(get_db),
    current_user: AuthUser = require_roles("admin"),
) -> Brand:
    """PRD-v5.1 BRAND-1: 新建品牌包（工作区内按 slug 唯一，跨工作区不冲突），自动记录 v1 版本快照。"""
    slug = req.brand_id.strip()
    if _resolve_brand(db, slug) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Brand '{slug}' 已存在")

    # If another tenant/workspace already uses this PK string, assign a collision-free internal brand_id
    pk_taken = db.scalar(
        select(Brand.brand_id)
        .where(Brand.brand_id == slug)
        .execution_options(skip_tenant_filter=True)
    )
    internal_bid = f"{slug[:48]}-{uuid.uuid4().hex[:8]}" if pk_taken is not None else slug

    data = req.model_dump(exclude={"change_note"})
    data["brand_id"] = internal_bid
    data["slug"] = slug
    data["brand_messages"] = [m.model_dump() for m in req.brand_messages]
    data["verified_features"] = [f.model_dump() for f in req.verified_features]
    brand = Brand(**data)
    db.add(brand)
    db.flush()
    db.add(
        BrandVersion(
            brand_id=brand.brand_id,
            version=brand.version,
            snapshot=_brand_snapshot(brand),
            change_note=req.change_note,
            operator=resolve_actor_name(current_user, "operator"),
        )
    )
    db.commit()
    db.refresh(brand)
    return brand


@router.patch("/brands/{brand_id}", response_model=BrandOut)
def update_brand(
    brand_id: str,
    req: BrandUpdate,
    db: Session = Depends(get_db),
    current_user: AuthUser = require_roles("admin"),
) -> Brand:
    """PRD-v5.1 BRAND-4: 编辑品牌包并生成新版本快照。"""
    brand = _resolve_brand(db, brand_id)
    if brand is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Brand '{brand_id}' not found")

    updates = req.model_dump(exclude_unset=True, exclude={"change_note", "operator"})
    if "brand_messages" in updates and req.brand_messages is not None:
        updates["brand_messages"] = [m.model_dump() for m in req.brand_messages]
    if "verified_features" in updates and req.verified_features is not None:
        updates["verified_features"] = [f.model_dump() for f in req.verified_features]

    for k, v in updates.items():
        setattr(brand, k, v)
    brand.version += 1
    db.flush()
    db.add(
        BrandVersion(
            brand_id=brand.brand_id,
            version=brand.version,
            snapshot=_brand_snapshot(brand),
            change_note=req.change_note,
            operator=resolve_actor_name(current_user, req.operator),
        )
    )
    db.commit()
    db.refresh(brand)
    return brand


@router.get("/brands/{brand_id}/versions", response_model=list[BrandVersionOut])
def list_brand_versions(brand_id: str, db: Session = Depends(get_db)) -> list[BrandVersion]:
    brand = _resolve_brand(db, brand_id)
    if brand is None:
        return []
    stmt = (
        select(BrandVersion)
        .where(BrandVersion.brand_id == brand.brand_id)
        .order_by(BrandVersion.version.desc())
    )
    return list(db.scalars(stmt).all())


@router.post("/brands/{brand_id}/rollback/{target_version}", response_model=BrandOut)
def rollback_brand_version(
    brand_id: str,
    target_version: int,
    db: Session = Depends(get_db),
    current_user: AuthUser = require_roles("admin"),
) -> Brand:
    """PRD-v5.1 BRAND-4: 回退品牌包到指定历史版本并生成新版本号。"""
    brand = _resolve_brand(db, brand_id)
    if brand is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Brand '{brand_id}' not found")

    ver_row = db.scalar(
        select(BrandVersion).where(
            BrandVersion.brand_id == brand.brand_id,
            BrandVersion.version == target_version,
        )
    )
    if ver_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Version {target_version} not found")

    snap = dict(ver_row.snapshot or {})
    for k, v in snap.items():
        if k not in {"brand_id", "version"} and hasattr(brand, k):
            setattr(brand, k, v)
    brand.version += 1
    db.flush()
    db.add(
        BrandVersion(
            brand_id=brand.brand_id,
            version=brand.version,
            snapshot=_brand_snapshot(brand),
            change_note=f"回退至历史版本 v{target_version}",
            operator=resolve_actor_name(current_user, "operator"),
        )
    )
    db.commit()
    db.refresh(brand)
    return brand


@router.get("/markets", response_model=list[MarketPackOut])
def list_market_packs(db: Session = Depends(get_db)) -> list[MarketPack]:
    return list(db.scalars(select(MarketPack).order_by(MarketPack.market_id.asc())).all())


@router.get("/markets/{market_id}", response_model=MarketPackOut)
def get_market_pack(market_id: str, db: Session = Depends(get_db)) -> MarketPack:
    mid = market_id.strip().upper()
    mp = db.get(MarketPack, mid)
    if mp is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"MarketPack '{mid}' not found")
    return mp


@router.put("/markets/{market_id}", response_model=MarketPackOut, dependencies=[require_roles("admin")])
def upsert_market_pack(market_id: str, req: MarketPackUpsert, db: Session = Depends(get_db)) -> MarketPack:
    mid = market_id.strip().upper()
    mp = db.get(MarketPack, mid)
    data = req.model_dump()
    data["market_id"] = mid
    if mp is None:
        mp = MarketPack(**data)
        db.add(mp)
    else:
        for k, v in data.items():
            setattr(mp, k, v)
    db.commit()
    db.refresh(mp)
    return mp


@router.delete("/markets/{market_id}", status_code=status.HTTP_200_OK, dependencies=[require_roles("admin")])
def delete_market_pack(market_id: str, db: Session = Depends(get_db)) -> dict:
    """删除市场包；若有品牌包正在绑定该市场，则拒绝删除以防运行期引用失效。"""
    mid = market_id.strip().upper()
    mp = db.get(MarketPack, mid)
    if mp is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"MarketPack '{mid}' not found")

    bound_brands = list(db.scalars(select(Brand.brand_id).where(Brand.market == mid)).all())
    if bound_brands:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"市场包 '{mid}' 正被品牌包 {', '.join(bound_brands)} 引用，请先切换对应品牌包的关联市场后再删除",
        )

    db.delete(mp)
    db.commit()
    return {"deleted": True, "market_id": mid}


class PersonaUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=128)
    brand_id: str | None = None
    account_id: str | None = None
    confirmation_status: Literal["draft", "confirmed"] | None = None
    backstory: str | None = None
    personality_traits: list[str] | None = None
    tone_instructions: str | None = None
    writing_style: dict | None = None
    allowed_genres: list[str] | None = None
    allowed_skeletons: dict | list | None = None
    must_avoid: list[str] | None = None
    pr_ratio_cap: float | None = Field(default=None, ge=0.0, le=1.0)
    publish_policy: dict | None = None


@router.get("/personas", response_model=list[PersonaOut])
def list_personas(db: Session = Depends(get_db)) -> list[Persona]:
    return list(db.scalars(select(Persona).order_by(Persona.persona_key.asc())).all())


@router.post("/personas", response_model=PersonaOut, status_code=status.HTTP_201_CREATED)
def create_persona(req: PersonaCreate, db: Session = Depends(get_db)) -> Persona:
    """新增写作人设 (Persona)。"""
    key = req.persona_id.strip()
    existing = db.scalar(select(Persona).where(Persona.persona_key == key))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Persona '{key}' 已存在")

    tone = req.tone_instructions.strip() or (
        f"Backstory: {req.backstory}. Traits: {', '.join(req.personality_traits)}."
    )
    persona = Persona(
        persona_key=key,
        version=req.version,
        brand_id=req.brand_id,
        account_id=req.account_id,
        confirmation_status=req.confirmation_status,
        name=req.display_name.strip(),
        backstory=req.backstory,
        personality_traits=req.personality_traits,
        tone_instructions=tone,
        writing_style=req.writing_style,
        allowed_genres=req.allowed_genres or ["short-story", "chat-log", "profile-card", "ask"],
        allowed_skeletons=req.allowed_skeletons or {"mode": "all_except", "excluded_case_ids": []},
        must_avoid_topics=req.must_avoid,
        pr_ratio_cap=req.pr_ratio_cap,
        publish_policy=req.publish_policy,
    )
    db.add(persona)
    db.commit()
    db.refresh(persona)
    return persona


@router.patch("/personas/{persona_id}", response_model=PersonaOut)
def update_persona(persona_id: str, req: PersonaUpdate, db: Session = Depends(get_db)) -> Persona:
    """修改写作人设配置。"""
    persona = db.get(Persona, persona_id)
    if persona is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Persona '{persona_id}' not found")

    if req.display_name is not None:
        persona.name = req.display_name.strip()
    if req.brand_id is not None:
        persona.brand_id = req.brand_id or None
    if req.account_id is not None:
        persona.account_id = req.account_id or None
    if req.confirmation_status is not None:
        persona.confirmation_status = req.confirmation_status
    if req.backstory is not None:
        persona.backstory = req.backstory
    if req.personality_traits is not None:
        persona.personality_traits = req.personality_traits
    if req.tone_instructions is not None:
        persona.tone_instructions = req.tone_instructions
    if req.writing_style is not None:
        persona.writing_style = req.writing_style
    if req.allowed_genres is not None:
        persona.allowed_genres = req.allowed_genres
    if req.allowed_skeletons is not None:
        persona.allowed_skeletons = req.allowed_skeletons
    if req.must_avoid is not None:
        persona.must_avoid_topics = req.must_avoid
    if req.pr_ratio_cap is not None:
        persona.pr_ratio_cap = req.pr_ratio_cap
    if req.publish_policy is not None:
        persona.publish_policy = req.publish_policy

    db.commit()
    db.refresh(persona)
    return persona


@router.delete("/personas/{persona_id}", status_code=status.HTTP_200_OK)
def delete_persona(persona_id: str, db: Session = Depends(get_db)) -> dict:
    """删除写作人设；若已有历史生成候选则拒绝删除以保护历史数据。"""
    persona = db.get(Persona, persona_id)
    if persona is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Persona '{persona_id}' not found")

    cand_count = db.scalar(select(func.count(Candidate.id)).where(Candidate.persona_id == persona_id)) or 0
    if cand_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"该人设已关联 {cand_count} 条历史生成记录，为保护归因数据禁止删除，请直接编辑调整配置",
        )

    key = persona.persona_key
    db.delete(persona)
    db.commit()
    return {"deleted": True, "persona_id": persona_id, "persona_key": key}


@router.get("/accounts", response_model=list[AccountOut])
def list_accounts(
    account_status: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
) -> list[AccountOut]:
    """列出已配置的 Threads 发布账号（脱敏返回 Token 摘要与剩余有效天数）。"""
    stmt = select(Account).order_by(Account.created_at.asc())
    if account_status:
        stmt = stmt.where(Account.status == account_status)
    return [_to_account_out(acc) for acc in db.scalars(stmt).all()]


@router.post("/accounts", response_model=AccountOut, status_code=status.HTTP_201_CREATED, dependencies=[require_roles("admin")])
def create_account(req: AccountCreate, db: Session = Depends(get_db)) -> AccountOut:
    """新增 Threads 发布账号（Token 必填，默认保存前校验 Token 连通性）。"""
    normalized_handle = req.handle.strip()
    if not normalized_handle.startswith("@"):
        normalized_handle = f"@{normalized_handle}"

    display_name = req.display_name.strip()
    avatar_url: str | None = None

    if req.verify_before_save:
        try:
            profile = verify_threads_profile(req.oauth_access_token)
            if profile.get("username"):
                normalized_handle = f"@{profile['username']}"
            if profile.get("name"):
                display_name = str(profile["name"])
            avatar_url = profile.get("threads_profile_picture_url")
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Threads OAuth Token 校验失败，无法保存：{sanitize_error_message(str(exc))}",
            ) from exc

    existing = db.scalar(select(Account).where(Account.handle == normalized_handle))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"账号 {normalized_handle} 已存在")

    enforce_workspace_quota(db, "accounts", increment=1)

    acc = Account(
        handle=normalized_handle,
        display_name=display_name,
        avatar_url=avatar_url,
        oauth_access_token=req.oauth_access_token,
        oauth_token_expires_at=datetime.now(timezone.utc) + timedelta(days=60),
        status="ACTIVE",
        role=req.role,
        tester_invite_status=req.tester_invite_status,
        timezone=req.timezone,
        schedule_config=req.schedule_config.model_dump(),
        brand_id=req.brand_id,
    )
    db.add(acc)
    db.commit()
    db.refresh(acc)
    return _to_account_out(acc)


@router.patch("/accounts/{account_id}", response_model=AccountOut, dependencies=[require_roles("admin")])
def update_account(account_id: str, req: AccountUpdate, db: Session = Depends(get_db)) -> AccountOut:
    """修改账号显示名、状态或更换 Threads OAuth Token。"""
    acc = db.get(Account, account_id)
    if acc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Account '{account_id}' not found")

    if req.oauth_access_token is not None:
        if req.verify_before_save:
            try:
                profile = verify_threads_profile(req.oauth_access_token)
                if profile.get("name") and req.display_name is None:
                    acc.display_name = str(profile["name"])
                if profile.get("threads_profile_picture_url"):
                    acc.avatar_url = profile.get("threads_profile_picture_url")
            except Exception as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"新 Threads OAuth Token 校验失败：{sanitize_error_message(str(exc))}",
                ) from exc
        acc.oauth_access_token = req.oauth_access_token
        acc.oauth_token_expires_at = datetime.now(timezone.utc) + timedelta(days=60)

    if req.display_name is not None:
        acc.display_name = req.display_name.strip()
    if req.status is not None:
        acc.status = req.status
    if req.role is not None:
        acc.role = req.role
    if req.tester_invite_status is not None:
        acc.tester_invite_status = req.tester_invite_status
    if req.timezone is not None:
        acc.timezone = req.timezone
    if req.schedule_config is not None:
        acc.schedule_config = req.schedule_config.model_dump()
    if req.brand_id is not None:
        acc.brand_id = req.brand_id or None

    db.commit()
    db.refresh(acc)
    return _to_account_out(acc)


@router.post("/accounts/{account_id}/verify", dependencies=[require_roles("admin")])
def verify_single_account(account_id: str, db: Session = Depends(get_db)) -> dict:
    """实测指定账号 Token 连通性，同步主页昵称/头像，更新 28 天保活时间并写入自测审计日志。"""
    acc = db.get(Account, account_id)
    if acc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Account '{account_id}' not found")

    now = datetime.now(timezone.utc)
    try:
        profile = verify_threads_profile(acc.oauth_access_token)
    except Exception as exc:
        safe_err = sanitize_error_message(str(exc))
        db.add(
            ApiSelfTestLog(
                account_id=acc.id,
                test_type="verify_token",
                passed=False,
                summary=f"Token 连通性校验失败：{safe_err}",
                detail={"handle": acc.handle, "error": safe_err, "source": "accounts_verify"},
            )
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"账号连通性校验失败：{safe_err}",
        ) from exc

    if profile.get("name"):
        acc.display_name = str(profile["name"])
    if profile.get("threads_profile_picture_url"):
        acc.avatar_url = profile.get("threads_profile_picture_url")
    acc.last_permission_check_at = now
    db.add(
        ApiSelfTestLog(
            account_id=acc.id,
            test_type="verify_token",
            passed=True,
            summary=f"Token 有效：@{profile.get('username', acc.handle)}（已同步资料与 28 天保活心跳）",
            detail={"handle": acc.handle, "profile": profile, "source": "accounts_verify"},
        )
    )
    db.commit()
    db.refresh(acc)
    return {"account": _to_account_out(acc).model_dump(mode="json"), "profile": profile}


@router.post("/accounts/{account_id}/refresh-token", response_model=AccountOut, dependencies=[require_roles("admin")])
def refresh_single_account_token(account_id: str, db: Session = Depends(get_db)) -> AccountOut:
    """手动触发指定账号的长期 OAuth Token 刷新。"""
    acc = db.get(Account, account_id)
    if acc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Account '{account_id}' not found")

    # Force refresh by setting threshold check via temporary expiry override
    original_exp = acc.oauth_token_expires_at
    acc.oauth_token_expires_at = datetime.now(timezone.utc) + timedelta(hours=1)
    try:
        refresh_token_if_needed(db, acc, now=datetime.now(timezone.utc), dry_run=False)
        db.commit()
        db.refresh(acc)
    except Exception as exc:
        acc.oauth_token_expires_at = original_exp
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"刷新 Token 失败：{sanitize_error_message(str(exc))}",
        ) from exc

    return _to_account_out(acc)


@router.delete("/accounts/{account_id}", status_code=status.HTTP_200_OK, dependencies=[require_roles("admin")])
def delete_account(account_id: str, db: Session = Depends(get_db)) -> dict:
    """删除账号；若存在历史发布任务或候选记录，默认阻断删除并提示改为停用 (SUSPENDED)。"""
    acc = db.get(Account, account_id)
    if acc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Account '{account_id}' not found")

    task_count = db.scalar(select(func.count(PublishTask.id)).where(PublishTask.account_id == account_id)) or 0
    cand_count = db.scalar(select(func.count(Candidate.id)).where(Candidate.account_id == account_id)) or 0
    if task_count > 0 or cand_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"该账号已关联 {task_count} 条发布任务与 {cand_count} 条候选记录，为保护历史归因数据禁止物理删除，请改为「停用 (SUSPENDED)」",
        )

    handle = acc.handle
    db.delete(acc)
    db.commit()
    return {"deleted": True, "account_id": account_id, "handle": handle}
