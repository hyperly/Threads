"""AI Daily-Life Autopilot, Persona Life Bible, Fact Ledger, and Hot Topics REST APIs."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import AuthUser, require_permissions, require_roles
from app.models.account import Account, DEFAULT_AUTOPILOT_CONFIG, Persona
from app.models.autopilot import HotTopic, PersonaFact
from app.models.candidate import Candidate
from app.models.memory_engage import PostMemory
from app.models.publish import PublishTask
from app.services.audit_service import record_audit_event
from app.services.daily_autopilot import (
    confirm_daily_candidate,
    generate_autopilot_slot,
    rewrite_slot_with_new_topic,
    run_autopilot_tick,
    save_daily_draft,
    swap_candidate_with_backup,
)
from app.services.hot_topics import (
    classify_topic_safety,
    get_hot_topic_sources_config,
    refresh_hot_topics,
    save_hot_topic_sources_config,
)
from app.services.ocr_service import recognize_hot_topic_from_image
from app.services.life_bible_and_facts import (
    draft_life_bible_for_persona,
    sync_canon_facts_from_life_bible,
)
from app.services.review import discard_candidate

router = APIRouter(tags=["daily-life-autopilot"])


# --- Schemas ---
class AutopilotConfigUpdateRequest(BaseModel):
    autopilot_mode: Literal["off", "review_required", "auto_unless_vetoed"]
    autopilot_config: dict[str, Any] | None = None


class AutopilotRunRequest(BaseModel):
    account_id: str
    target_date: date | None = None
    hot_topic_id: str | None = None
    custom_topic: str | None = Field(default=None, max_length=240)


class DraftSaveRequest(BaseModel):
    body: str = Field(..., min_length=1, max_length=1000)
    edit_note: str = Field(default="人工精修保存", max_length=200)


class DraftConfirmRequest(BaseModel):
    body: str | None = Field(default=None, max_length=1000)
    accept_setting_changes: bool = False
    scheduled_at: datetime | None = None


class DraftDiscardRequest(BaseModel):
    reason: str = Field(default="人工删除草稿", max_length=300)
    replace_slot: bool = False


class RewriteTopicRequest(BaseModel):
    hot_topic_id: str | None = None
    custom_topic: str | None = Field(default=None, max_length=240)


class LifeBibleUpdateRequest(BaseModel):
    life_bible: dict[str, Any]
    sync_canon_facts: bool = True


class PersonaFactCreateRequest(BaseModel):
    category: str = Field(default="event", max_length=32)
    fact_key: str | None = Field(default=None, max_length=64)
    statement: str = Field(..., min_length=2, max_length=400)
    durability: Literal["permanent", "long_term", "temporary", "one_off"] = "long_term"
    locked: bool = False


class PersonaFactUpdateRequest(BaseModel):
    statement: str | None = Field(default=None, min_length=2, max_length=400)
    category: str | None = Field(default=None, max_length=32)
    durability: Literal["permanent", "long_term", "temporary", "one_off"] | None = None
    status: Literal["active", "superseded", "retracted"] | None = None
    locked: bool | None = None


class PersonaFactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    persona_id: str
    account_id: str | None = None
    category: str
    fact_key: str | None = None
    statement: str
    durability: str
    source_type: str
    source_ref_id: str | None = None
    status: str
    locked: bool
    created_at: datetime
    updated_at: datetime


class HotTopicCreateRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=240)
    summary: str = Field(default="", max_length=500)
    market: str = Field(default="US", max_length=16)
    source_url: str | None = Field(default=None, max_length=500)
    ttl_hours: int = Field(default=36, ge=1, le=168)


class HotTopicUpdateRequest(BaseModel):
    status: Literal["active", "approved", "blocked", "expired"]


class CustomRssFeedIn(BaseModel):
    id: str | None = Field(default=None, max_length=64)
    name: str = Field(..., min_length=1, max_length=40)
    url: str = Field(..., min_length=8, max_length=500)
    market: str = Field(default="ALL", max_length=16)
    enabled: bool = True


class HotTopicSourcesUpdateRequest(BaseModel):
    google_trends_enabled: bool = True
    wikimedia_enabled: bool = True
    demo_fallback_enabled: bool = True
    custom_rss_feeds: list[CustomRssFeedIn] = Field(default_factory=list)


class HotTopicOcrRequest(BaseModel):
    image_base64: str = Field(..., min_length=16)
    filename: str | None = Field(default=None, max_length=200)
    language: str = Field(default="", max_length=24)


class HotTopicOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    market: str
    source: str
    title: str
    summary: str
    source_url: str | None = None
    category: str
    safety_level: str
    status: str
    first_seen_at: datetime
    expires_at: datetime | None = None
    created_at: datetime


def _format_local_time(dt: datetime | None, tz_name: str) -> str:
    if dt is None:
        return ""
    try:
        tz = ZoneInfo(tz_name or "America/New_York")
    except Exception:
        tz = ZoneInfo("America/New_York")
    utc_dt = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    local = utc_dt.astimezone(tz)
    return f"{local.strftime('%Y-%m-%d %H:%M')} {local.tzname() or tz_name}"


def _serialize_queue_item(db: Session, task: PublishTask) -> dict[str, Any]:
    cand = db.get(Candidate, task.candidate_id) if task.candidate_id else None
    acc = db.get(Account, task.account_id) if task.account_id else None
    persona = db.get(Persona, cand.persona_id) if (cand and cand.persona_id) else None
    backups: list[dict[str, Any]] = []
    if cand and cand.slot_group_id:
        for b in db.scalars(
            select(Candidate).where(
                Candidate.slot_group_id == cand.slot_group_id,
                Candidate.id != cand.id,
                Candidate.review_status != "DISCARDED",
            )
        ).all():
            backups.append(
                {
                    "id": b.id,
                    "body": b.body,
                    "topic_source": b.topic_source,
                    "topic_label": b.topic_label,
                    "risk_level": b.risk_level,
                    "ai_flavor_score": b.ai_flavor_score,
                }
            )
    tz_name = (acc.timezone if acc else "America/New_York") or "America/New_York"
    return {
        "task_id": task.id,
        "account_id": task.account_id,
        "account_handle": acc.handle if acc else "",
        "account_display_name": acc.display_name if acc else "",
        "account_timezone": tz_name,
        "account_autopilot_mode": acc.autopilot_mode if acc else "off",
        "persona_id": persona.id if persona else None,
        "persona_name": persona.name if persona else "",
        "persona_key": persona.persona_key if persona else "",
        "status": task.status,
        "approval_state": task.approval_state,
        "scheduled_at": task.scheduled_at.isoformat() if task.scheduled_at else None,
        "local_time_display": _format_local_time(task.scheduled_at, tz_name),
        "approval_deadline_at": task.approval_deadline_at.isoformat() if task.approval_deadline_at else None,
        "latest_publish_at": task.latest_publish_at.isoformat() if task.latest_publish_at else None,
        "threads_post_id": task.threads_post_id,
        "error_message": task.error_message,
        "candidate": (
            {
                "id": cand.id,
                "body": cand.body,
                "char_count": len(cand.body or ""),
                "origin": cand.origin,
                "lane": cand.lane,
                "topic_source": cand.topic_source,
                "topic_label": cand.topic_label,
                "hot_topic_id": cand.hot_topic_id,
                "risk_level": cand.risk_level,
                "risk_reasons": list(cand.risk_reasons or []),
                "introduced_facts": list(cand.introduced_facts or []),
                "human_edited": bool(cand.human_edited),
                "review_status": cand.review_status,
                "ai_flavor_score": cand.ai_flavor_score,
                "gate_report": cand.gate_report,
                "comment_angles": list(cand.comment_angles or []),
                "created_at": cand.created_at.isoformat() if cand.created_at else None,
            }
            if cand
            else None
        ),
        "backups": backups,
    }


# --- Account Autopilot Config ---
@router.get("/autopilot/accounts")
def list_autopilot_accounts(
    _actor: AuthUser = require_permissions("candidate:read"),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    """列出当前工作区全部账号及其日常贴自动驾驶配置与绑定人设状态。"""
    accounts = list(db.scalars(select(Account).order_by(Account.created_at.asc())).all())
    personas = list(db.scalars(select(Persona)).all())
    persona_by_acc = {p.account_id: p for p in personas if p.account_id}
    fallback_persona = personas[0] if personas else None

    out: list[dict[str, Any]] = []
    for acc in accounts:
        p = persona_by_acc.get(acc.id) or fallback_persona
        out.append(
            {
                "id": acc.id,
                "handle": acc.handle,
                "display_name": acc.display_name,
                "status": acc.status,
                "timezone": acc.timezone,
                "schedule_config": acc.schedule_config,
                "autopilot_mode": acc.autopilot_mode,
                "autopilot_config": {**DEFAULT_AUTOPILOT_CONFIG, **(acc.autopilot_config or {})},
                "persona_id": p.id if p else None,
                "persona_name": p.name if p else None,
                "persona_bound": acc.id in persona_by_acc,
                "has_life_bible": bool(p and p.life_bible),
            }
        )
    return out


@router.put("/accounts/{account_id}/autopilot")
def update_account_autopilot(
    account_id: str,
    req: AutopilotConfigUpdateRequest,
    request: Request,
    actor: AuthUser = require_roles("admin", "operator"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """配置账号日常贴自动发布模式与参数（切换为 auto_unless_vetoed 自动发模式建议管理员或授权运营确认并留痕）。"""
    acc = db.get(Account, account_id)
    if acc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="账号不存在")

    before = {"autopilot_mode": acc.autopilot_mode, "autopilot_config": acc.autopilot_config}
    acc.autopilot_mode = req.autopilot_mode
    if req.autopilot_config is not None:
        acc.autopilot_config = {**DEFAULT_AUTOPILOT_CONFIG, **(acc.autopilot_config or {}), **req.autopilot_config}

    record_audit_event(
        db,
        actor=actor,
        action="autopilot.update_account",
        resource_type="account",
        resource_id=acc.id,
        summary=f"更新账号 {acc.handle} 日常贴自动驾驶模式为 {acc.autopilot_mode}",
        before=before,
        after={"autopilot_mode": acc.autopilot_mode, "autopilot_config": acc.autopilot_config},
        request=request,
    )
    db.commit()
    db.refresh(acc)
    return {
        "id": acc.id,
        "handle": acc.handle,
        "autopilot_mode": acc.autopilot_mode,
        "autopilot_config": acc.autopilot_config,
    }


@router.post("/accounts/{account_id}/autopilot/pause")
def pause_account_autopilot(
    account_id: str,
    request: Request,
    actor: AuthUser = require_roles("admin", "operator"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    acc = db.get(Account, account_id)
    if acc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="账号不存在")
    acc.autopilot_mode = "off"
    record_audit_event(
        db,
        actor=actor,
        action="autopilot.pause",
        resource_type="account",
        resource_id=acc.id,
        summary=f"暂停账号 {acc.handle} 日常贴自动发布",
        request=request,
    )
    db.commit()
    return {"id": acc.id, "autopilot_mode": "off"}


# --- Daily Autopilot Queue & Generation ---
@router.get("/autopilot/queue")
def get_autopilot_queue(
    account_id: str | None = Query(default=None),
    days: int = Query(default=7, ge=1, le=30),
    include_history: bool = Query(default=True),
    _actor: AuthUser = require_permissions("candidate:read"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """查询未来 N 天及近期日常贴待发队列（独立于现有 PR/手动发帖流程）。"""
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=3 if include_history else 0)
    until = now + timedelta(days=days + 1)

    stmt = (
        select(PublishTask)
        .join(Candidate, Candidate.id == PublishTask.candidate_id)
        .where(
            Candidate.lane == "daily_life",
            Candidate.review_status != "DISCARDED",
            PublishTask.status != "CANCELED",
            PublishTask.scheduled_at >= since,
            PublishTask.scheduled_at <= until,
        )
        .order_by(PublishTask.scheduled_at.asc())
    )
    if account_id:
        stmt = stmt.where(PublishTask.account_id == account_id)

    tasks = list(db.scalars(stmt).all())
    items = [_serialize_queue_item(db, t) for t in tasks]
    awaiting_count = sum(1 for i in items if i["status"] == "AWAITING_APPROVAL")
    scheduled_count = sum(1 for i in items if i["status"] == "SCHEDULED")
    published_count = sum(1 for i in items if i["status"] == "PUBLISHED")
    return {
        "total": len(items),
        "awaiting_count": awaiting_count,
        "scheduled_count": scheduled_count,
        "published_count": published_count,
        "items": items,
    }


@router.post("/autopilot/run", status_code=status.HTTP_201_CREATED)
def trigger_autopilot_generate(
    req: AutopilotRunRequest,
    request: Request,
    actor: AuthUser = require_permissions("generation:create"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """立即为指定账号生成下一时段的生活日常贴（主稿 + 备稿）并排入待发队列。"""
    acc = db.get(Account, req.account_id)
    if acc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="账号不存在")
    try:
        res = generate_autopilot_slot(
            db,
            acc,
            target_date=req.target_date,
            hot_topic_id=req.hot_topic_id,
            custom_topic=req.custom_topic,
            actor_user_id=actor.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    record_audit_event(
        db,
        actor=actor,
        action="autopilot.generate",
        resource_type="publish_task",
        resource_id=res["task"].id,
        summary=f"为 {acc.handle} 生成日常贴（来源：{res['primary'].topic_source}，风险：{res['primary'].risk_level}）",
        request=request,
        commit=True,
    )
    return _serialize_queue_item(db, res["task"])


@router.post("/autopilot/tick")
def trigger_autopilot_tick_manual(
    _actor: AuthUser = require_roles("admin", "operator"),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """手动触发一次自动排产与截止判定（便于测试与演示）。"""
    return run_autopilot_tick(db)


# --- Human Rescue Actions on Candidates (Save verbatim / Confirm / Discard / Swap / Rewrite Topic) ---
@router.patch("/candidates/{candidate_id}/draft")
def save_candidate_draft_verbatim(
    candidate_id: str,
    req: DraftSaveRequest,
    request: Request,
    actor: AuthUser = require_permissions("candidate:edit"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """人工只保存修改（原样保留每个字，绝不触发 AI 改写），并即时重跑一致性与安全检查。"""
    try:
        cand = save_daily_draft(db, candidate_id, body=req.body, edit_note=req.edit_note)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    record_audit_event(
        db,
        actor=actor,
        action="candidate.save_draft",
        resource_type="candidate",
        resource_id=cand.id,
        summary=f"人工原样保存日常贴草稿 {cand.id[:8]}（风险：{cand.risk_level}）",
        request=request,
        commit=True,
    )
    task = db.scalar(
        select(PublishTask).where(PublishTask.candidate_id == cand.id).order_by(PublishTask.created_at.desc())
    )
    if task is not None:
        return _serialize_queue_item(db, task)
    return {
        "candidate": {
            "id": cand.id,
            "body": cand.body,
            "human_edited": cand.human_edited,
            "risk_level": cand.risk_level,
            "risk_reasons": cand.risk_reasons,
            "review_status": cand.review_status,
            "gate_report": cand.gate_report,
        }
    }


@router.post("/candidates/{candidate_id}/confirm")
def confirm_candidate_for_publish(
    candidate_id: str,
    req: DraftConfirmRequest,
    request: Request,
    actor: AuthUser = require_permissions("review:approve"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """保存并确认日常贴，将待发任务推进为正式 SCHEDULED 排期。"""
    try:
        cand, task = confirm_daily_candidate(
            db,
            candidate_id,
            body=req.body,
            accept_setting_changes=req.accept_setting_changes,
            scheduled_at=req.scheduled_at,
        )
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    record_audit_event(
        db,
        actor=actor,
        action="autopilot.confirm",
        resource_type="publish_task",
        resource_id=task.id,
        summary=f"确认放行日常贴 {cand.id[:8]}，进入正式排期",
        request=request,
        commit=True,
    )
    return _serialize_queue_item(db, task)


@router.post("/candidates/{candidate_id}/discard")
def discard_candidate_endpoint(
    candidate_id: str,
    req: DraftDiscardRequest,
    request: Request,
    actor: AuthUser = require_permissions("candidate:edit"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """删除/丢弃草稿（无需关联案例元素），并可选立刻为同一时段补生成一条新稿。"""
    if req.replace_slot:
        try:
            new_cand, task = rewrite_slot_with_new_topic(db, candidate_id, actor_user_id=actor.id)
        except KeyError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
        record_audit_event(
            db,
            actor=actor,
            action="candidate.discard_and_replace",
            resource_type="candidate",
            resource_id=candidate_id,
            summary=f"删除草稿 {candidate_id[:8]}（原因：{req.reason}）并补生成 {new_cand.id[:8]}",
            request=request,
            commit=True,
        )
        return {"discarded": True, "replaced": True, "item": _serialize_queue_item(db, task) if task else None}

    try:
        cand = discard_candidate(db, candidate_id, reason=req.reason)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    record_audit_event(
        db,
        actor=actor,
        action="candidate.discard",
        resource_type="candidate",
        resource_id=cand.id,
        status="warning",
        summary=f"删除草稿 {cand.id[:8]}（原因：{cand.discard_reason}）",
        request=request,
        commit=True,
    )
    return {"discarded": True, "replaced": False, "candidate_id": cand.id}


@router.post("/candidates/{candidate_id}/swap")
def swap_candidate_backup_endpoint(
    candidate_id: str,
    request: Request,
    actor: AuthUser = require_permissions("candidate:edit"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """一键切换至同时段备稿。"""
    try:
        new_cand, task = swap_candidate_with_backup(db, candidate_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    record_audit_event(
        db,
        actor=actor,
        action="autopilot.swap",
        resource_type="candidate",
        resource_id=new_cand.id,
        summary=f"日常贴切换为备稿 {new_cand.id[:8]}",
        request=request,
        commit=True,
    )
    return _serialize_queue_item(db, task) if task else {"candidate_id": new_cand.id}


@router.post("/candidates/{candidate_id}/rewrite-topic")
def rewrite_candidate_topic_endpoint(
    candidate_id: str,
    req: RewriteTopicRequest,
    request: Request,
    actor: AuthUser = require_permissions("generation:create"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """换一个热点或生活话题重新生成当前时段日常贴。"""
    try:
        new_cand, task = rewrite_slot_with_new_topic(
            db,
            candidate_id,
            hot_topic_id=req.hot_topic_id,
            custom_topic=req.custom_topic,
            actor_user_id=actor.id,
        )
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    record_audit_event(
        db,
        actor=actor,
        action="autopilot.rewrite_topic",
        resource_type="candidate",
        resource_id=new_cand.id,
        summary=f"日常贴换话题重写为 {new_cand.id[:8]}（主题：{new_cand.topic_label}）",
        request=request,
        commit=True,
    )
    return _serialize_queue_item(db, task) if task else {"candidate_id": new_cand.id}


# --- Persona Life Bible & Fact Ledger ---
@router.get("/personas/{persona_id}/life-bible")
def get_persona_life_bible(
    persona_id: str,
    _actor: AuthUser = require_permissions("persona:read"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    persona = db.get(Persona, persona_id)
    if persona is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="人设不存在")
    return {
        "persona_id": persona.id,
        "persona_key": persona.persona_key,
        "name": persona.name,
        "version": persona.version,
        "life_bible": dict(persona.life_bible or {}),
    }


@router.post("/personas/{persona_id}/life-bible/draft")
def draft_persona_life_bible(
    persona_id: str,
    _actor: AuthUser = require_permissions("persona:write"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """根据现有人设资料与历史帖子，一键起草结构化生活设定（草稿，保存后生效）。"""
    persona = db.get(Persona, persona_id)
    if persona is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="人设不存在")
    mems = (
        list(
            db.scalars(
                select(PostMemory)
                .where(PostMemory.account_id == persona.account_id)
                .order_by(PostMemory.created_at.desc())
                .limit(10)
            ).all()
        )
        if persona.account_id
        else []
    )
    draft = draft_life_bible_for_persona(persona, mems)
    return {"persona_id": persona.id, "life_bible": draft}


@router.put("/personas/{persona_id}/life-bible")
def update_persona_life_bible(
    persona_id: str,
    req: LifeBibleUpdateRequest,
    request: Request,
    actor: AuthUser = require_permissions("persona:write"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    persona = db.get(Persona, persona_id)
    if persona is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="人设不存在")
    persona.life_bible = dict(req.life_bible or {})
    persona.version = int(persona.version or 1) + 1
    synced = sync_canon_facts_from_life_bible(db, persona) if req.sync_canon_facts else 0
    record_audit_event(
        db,
        actor=actor,
        action="persona.update_life_bible",
        resource_type="persona",
        resource_id=persona.id,
        summary=f"更新人设「{persona.name}」生活设定（v{persona.version}，同步 {synced} 条核心事实）",
        request=request,
    )
    db.commit()
    db.refresh(persona)
    return {
        "persona_id": persona.id,
        "version": persona.version,
        "synced_facts": synced,
        "life_bible": persona.life_bible,
    }


@router.get("/personas/{persona_id}/facts", response_model=list[PersonaFactOut])
def list_persona_facts(
    persona_id: str,
    _actor: AuthUser = require_permissions("persona:read"),
    db: Session = Depends(get_db),
) -> list[PersonaFact]:
    return list(
        db.scalars(
            select(PersonaFact)
            .where(PersonaFact.persona_id == persona_id)
            .order_by(PersonaFact.locked.desc(), PersonaFact.created_at.desc())
        ).all()
    )


@router.post("/personas/{persona_id}/facts", response_model=PersonaFactOut, status_code=status.HTTP_201_CREATED)
def create_persona_fact(
    persona_id: str,
    req: PersonaFactCreateRequest,
    _actor: AuthUser = require_permissions("persona:write"),
    db: Session = Depends(get_db),
) -> PersonaFact:
    persona = db.get(Persona, persona_id)
    if persona is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="人设不存在")
    row = PersonaFact(
        persona_id=persona.id,
        account_id=persona.account_id,
        category=req.category.strip(),
        fact_key=req.fact_key.strip() if req.fact_key else None,
        statement=req.statement.strip(),
        durability=req.durability,
        source_type="manual",
        status="active",
        locked=req.locked,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.patch("/personas/{persona_id}/facts/{fact_id}", response_model=PersonaFactOut)
def update_persona_fact(
    persona_id: str,
    fact_id: str,
    req: PersonaFactUpdateRequest,
    _actor: AuthUser = require_permissions("persona:write"),
    db: Session = Depends(get_db),
) -> PersonaFact:
    row = db.get(PersonaFact, fact_id)
    if row is None or row.persona_id != persona_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="事实条目不存在")
    if req.statement is not None:
        row.statement = req.statement.strip()
    if req.category is not None:
        row.category = req.category.strip()
    if req.durability is not None:
        row.durability = req.durability
    if req.status is not None:
        row.status = req.status
    if req.locked is not None:
        row.locked = req.locked
    db.commit()
    db.refresh(row)
    return row


@router.delete("/personas/{persona_id}/facts/{fact_id}")
def retract_persona_fact(
    persona_id: str,
    fact_id: str,
    _actor: AuthUser = require_permissions("persona:write"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """将事实标记为 retracted（按 MEM-5 仍保留留痕以防前后矛盾）。"""
    row = db.get(PersonaFact, fact_id)
    if row is None or row.persona_id != persona_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="事实条目不存在")
    row.status = "retracted"
    db.commit()
    return {"retracted": True, "id": row.id}


# --- Hot Topics Radar ---
@router.get("/hot-topics", response_model=list[HotTopicOut])
def list_hot_topics(
    market: str | None = Query(default=None),
    include_blocked: bool = Query(default=False),
    limit: int = Query(default=30, ge=1, le=100),
    _actor: AuthUser = require_permissions("candidate:read"),
    db: Session = Depends(get_db),
) -> list[HotTopic]:
    stmt = select(HotTopic).order_by(HotTopic.created_at.desc()).limit(limit)
    if market:
        stmt = stmt.where(HotTopic.market == market.strip().upper())
    if not include_blocked:
        stmt = stmt.where(HotTopic.status.in_(("active", "approved")))
    return list(db.scalars(stmt).all())


@router.get("/hot-topics/sources")
def get_hot_topic_sources_endpoint(
    actor: AuthUser = require_permissions("candidate:read"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """查看当前工作区的热点拉取信息源配置（内置源开关 + 自定义 RSS / Atom 订阅列表）。"""
    return get_hot_topic_sources_config(db, actor.workspace_id)


@router.put("/hot-topics/sources")
def update_hot_topic_sources_endpoint(
    req: HotTopicSourcesUpdateRequest,
    request: Request,
    actor: AuthUser = require_roles("admin", "operator"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """更新当前工作区的热点拉取信息源（支持启停内置源、增删自定义公开 RSS/Atom 源）。"""
    try:
        updated = save_hot_topic_sources_config(
            db,
            workspace_id=actor.workspace_id,
            google_trends_enabled=req.google_trends_enabled,
            wikimedia_enabled=req.wikimedia_enabled,
            demo_fallback_enabled=req.demo_fallback_enabled,
            custom_rss_feeds=[f.model_dump() for f in req.custom_rss_feeds],
            updated_by=actor.username,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    record_audit_event(
        db,
        actor=actor,
        action="hot_topics.update_sources",
        resource_type="hot_topic_sources",
        resource_id=actor.workspace_id or "ws_default",
        summary=(
            f"更新热点拉取源配置（GoogleTrends={req.google_trends_enabled}, "
            f"Wikimedia={req.wikimedia_enabled}, 自定义RSS={len(req.custom_rss_feeds)}个）"
        ),
        request=request,
        commit=True,
    )
    return updated


@router.post("/hot-topics/ocr")
def ocr_hot_topic_image_endpoint(
    req: HotTopicOcrRequest,
    _actor: AuthUser = require_permissions("candidate:edit"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """对上传的热点截图进行 OCR 文字识别，自动提取建议标题、背景摘要与安全初筛结果。"""
    try:
        return recognize_hot_topic_from_image(
            req.image_base64,
            db=db,
            language=req.language,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc


@router.post("/hot-topics/refresh")
def refresh_hot_topics_endpoint(
    market: str = Query(default="US"),
    actor: AuthUser = require_permissions("candidate:read"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """按当前工作区配置的热点源拉取当日热点（自动过滤禁区，断网时按配置降级演示热点）。"""
    return refresh_hot_topics(
        db,
        market=market,
        include_demo_fallback=True,
        tenant_id=actor.tenant_id,
        workspace_id=actor.workspace_id,
    )


@router.post("/hot-topics", response_model=HotTopicOut, status_code=status.HTTP_201_CREATED)
def create_manual_hot_topic(
    req: HotTopicCreateRequest,
    actor: AuthUser = require_permissions("candidate:edit"),
    db: Session = Depends(get_db),
) -> HotTopic:
    """人工录入一条热点话题（仅当前工作区可见，自动执行敏感安全分类）。"""
    now = datetime.now(timezone.utc)
    safety, category = classify_topic_safety(req.title, req.summary)
    row = HotTopic(
        tenant_id=actor.tenant_id,
        workspace_id=actor.workspace_id,
        market=req.market.strip().upper() or "US",
        source="manual",
        title=req.title.strip(),
        summary=req.summary.strip(),
        source_url=req.source_url.strip() if req.source_url else None,
        category=category,
        safety_level=safety,
        status="blocked" if safety == "blocked" else "approved",
        first_seen_at=now,
        expires_at=now + timedelta(hours=req.ttl_hours),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.patch("/hot-topics/{topic_id}", response_model=HotTopicOut)
def update_hot_topic_status(
    topic_id: str,
    req: HotTopicUpdateRequest,
    _actor: AuthUser = require_permissions("candidate:edit"),
    db: Session = Depends(get_db),
) -> HotTopic:
    row = db.get(HotTopic, topic_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="热点不存在")
    prev_guard = db.info.get("skip_tenant_write_guard", False)
    if row.tenant_id is None:
        db.info["skip_tenant_write_guard"] = True
    try:
        row.status = req.status
        db.commit()
        db.refresh(row)
    finally:
        db.info["skip_tenant_write_guard"] = prev_guard
    return row
