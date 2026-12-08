import random
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import AuthUser, require_permissions, require_roles
from app.services.audit_service import record_audit_event
from app.models.account import Account, DEFAULT_SCHEDULE_CONFIG, Persona
from app.models.candidate import Candidate
from app.models.publish import PublishTask
from app.schemas.review import PublishTaskCreateRequest, PublishTaskOut
from app.services.review import validate_persona_account_binding
from app.services.threads_publisher import (
    execute_publish_task,
    fetch_threads_recent_posts,
    sanitize_error_message,
    verify_threads_profile,
)

router = APIRouter(prefix="/publish", tags=["publish"])


class PublishTaskDetailOut(PublishTaskOut):
    candidate_body: str = ""
    candidate_genre: str = ""
    candidate_post_type: str = ""
    account_handle: str = ""
    account_display_name: str = ""
    persona_key: str = ""
    persona_name: str = ""
    persona_bound_account_id: str | None = None


class PublishTaskUpdateRequest(BaseModel):
    scheduled_at: datetime | None = None
    account_id: str | None = None
    allow_account_mismatch: bool = False


def _enrich_task(db: Session, task: PublishTask) -> PublishTaskDetailOut:
    cand = db.get(Candidate, task.candidate_id) if task.candidate_id else None
    acc = db.get(Account, task.account_id) if task.account_id else None
    persona = db.get(Persona, cand.persona_id) if (cand and cand.persona_id) else None
    base = PublishTaskOut.model_validate(task).model_dump()
    return PublishTaskDetailOut(
        **base,
        candidate_body=cand.body if cand else "",
        candidate_genre=cand.genre if cand else "",
        candidate_post_type=cand.post_type if cand else "",
        account_handle=acc.handle if acc else "",
        account_display_name=acc.display_name if acc else "",
        persona_key=persona.persona_key if persona else "",
        persona_name=persona.name if persona else "",
        persona_bound_account_id=persona.account_id if persona else None,
    )


@router.get("/accounts/verify", dependencies=[require_roles("admin")])
def verify_configured_threads_account(db: Session = Depends(get_db)) -> dict:
    """使用 Threads Graph API /v1.0/me 验证已配置测试账号与 OAuth Token，并同步资料至数据库。"""

    token = settings.threads_access_token.strip()
    if not token:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="未配置 THREADS_ACCESS_TOKEN")

    try:
        profile = verify_threads_profile(token)
        recent_posts = fetch_threads_recent_posts(token, limit=5)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Threads API 校验失败: {sanitize_error_message(str(exc))}",
        ) from exc

    username = profile.get("username")
    if username:
        account = db.scalar(select(Account).where(Account.handle.in_([f"@{username}", username])))
        if account is not None:
            account.display_name = profile.get("name") or account.display_name
            account.avatar_url = profile.get("threads_profile_picture_url")
            db.commit()

    return {"profile": profile, "recent_posts_count": len(recent_posts), "recent_posts": recent_posts}


@router.post("/tasks", response_model=PublishTaskDetailOut, status_code=status.HTTP_201_CREATED, dependencies=[require_roles("admin", "reviewer")])
def create_publish_task(
    req: PublishTaskCreateRequest,
    db: Session = Depends(get_db),
) -> PublishTaskDetailOut:
    """创建定时/立即发布任务（PRD-v5.1 SCHED-1 随机偏移 + SCHED-5 幂等防重复发）。"""

    cand = db.get(Candidate, req.candidate_id)
    if cand is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Candidate '{req.candidate_id}' not found")
    if cand.review_status != "APPROVED":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Candidate 状态为 '{cand.review_status}'，必须先通过人工审核才能创建发布任务",
        )

    idem_key = (req.idempotency_key or f"pub-{cand.id}").strip()
    existing = db.scalar(select(PublishTask).where(PublishTask.idempotency_key == idem_key))
    if existing is not None:
        if req.execute_immediately and existing.status != "PUBLISHED":
            existing = execute_publish_task(db, existing.id)
        return _enrich_task(db, existing)

    base_time = req.scheduled_at or datetime.now(timezone.utc)
    jitter = 0
    if req.apply_jitter and req.scheduled_at is not None and not req.execute_immediately:
        jitter = random.choice([-7, -5, -3, 3, 5, 7, 9, 11])
        base_time = base_time + timedelta(minutes=jitter)

    persona_obj = db.get(Persona, cand.persona_id) if cand.persona_id else None
    task = PublishTask(
        candidate_id=cand.id,
        account_id=cand.account_id,
        idempotency_key=idem_key,
        scheduled_at=base_time,
        jitter_minutes=jitter,
        latest_publish_at=req.latest_publish_at,
        brand_version=cand.brand_version,
        persona_version=persona_obj.version if persona_obj else None,
        status="SCHEDULED",
    )
    db.add(task)
    db.commit()
    db.refresh(task)

    if req.execute_immediately:
        task = execute_publish_task(db, task.id)
    return _enrich_task(db, task)


def _safe_zone(tz_name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo((tz_name or "America/New_York").strip())
    except Exception:
        return ZoneInfo("America/New_York")


def _parse_hhmm(val: str, fallback: tuple[int, int]) -> time:
    try:
        h, m = str(val).strip().split(":")
        return time(int(h), int(m))
    except Exception:
        return time(fallback[0], fallback[1])


@router.get("/recommend-slot")
def recommend_publish_slot(
    account_id: str = Query(...),
    target_date: date | None = Query(default=None),
    min_gap_minutes: int = Query(default=120, ge=30, le=1440),
    db: Session = Depends(get_db),
) -> dict:
    """P0-2: 按账号本地时区与每日时间窗随机推荐发布时间（默认每天 1 贴、19:00-21:00 随机落点）。"""

    account = db.get(Account, account_id)
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Account '{account_id}' not found")

    tz_name = (account.timezone or "America/New_York").strip()
    tz = _safe_zone(tz_name)
    cfg = {**DEFAULT_SCHEDULE_CONFIG, **(account.schedule_config or {})}
    posts_per_day = max(1, int(cfg.get("posts_per_day", 1)))
    win_start_str = str(cfg.get("window_start", "19:00"))
    win_end_str = str(cfg.get("window_end", "21:00"))
    randomize = bool(cfg.get("randomize_in_window", True))

    win_start_t = _parse_hhmm(win_start_str, (19, 0))
    win_end_t = _parse_hhmm(win_end_str, (21, 0))

    now_utc = datetime.now(timezone.utc)
    now_local = now_utc.astimezone(tz)
    scan_start_date = target_date or now_local.date()

    existing = list(
        db.scalars(
            select(PublishTask)
            .where(
                PublishTask.account_id == account_id,
                PublishTask.status.in_(["SCHEDULED", "PUBLISHED"]),
                PublishTask.scheduled_at >= now_utc - timedelta(days=2),
            )
            .order_by(PublishTask.scheduled_at.asc())
        ).all()
    )
    existing_local = [
        (
            t.scheduled_at.replace(tzinfo=timezone.utc)
            if t.scheduled_at.tzinfo is None
            else t.scheduled_at.astimezone(timezone.utc)
        ).astimezone(tz)
        for t in existing
    ]

    chosen_local: datetime | None = None
    for day_offset in range(14):
        cand_date = scan_start_date + timedelta(days=day_offset)
        day_tasks = [dt for dt in existing_local if dt.date() == cand_date]
        if len(day_tasks) >= posts_per_day:
            continue

        win_start_dt = datetime.combine(cand_date, win_start_t, tzinfo=tz)
        win_end_dt = datetime.combine(cand_date, win_end_t, tzinfo=tz)
        if win_end_dt <= win_start_dt:
            win_end_dt = win_start_dt + timedelta(hours=2)

        if cand_date == now_local.date():
            if now_local >= win_end_dt - timedelta(minutes=10):
                continue
            effective_start = max(win_start_dt, now_local + timedelta(minutes=10))
        elif cand_date < now_local.date():
            continue
        else:
            effective_start = win_start_dt

        total_window_mins = max(1, int((win_end_dt - win_start_dt).total_seconds() // 60))
        if posts_per_day > 1:
            seg_len = max(1, total_window_mins // posts_per_day)
            picked_seg: tuple[datetime, datetime] | None = None
            for seg_idx in range(posts_per_day):
                s_start = win_start_dt + timedelta(minutes=seg_idx * seg_len)
                s_end = win_end_dt if seg_idx == posts_per_day - 1 else (s_start + timedelta(minutes=seg_len))
                if s_end <= effective_start:
                    continue
                s_start = max(s_start, effective_start)
                if not any(s_start <= dt <= s_end for dt in day_tasks):
                    picked_seg = (s_start, s_end)
                    break
            seg_start, seg_end = picked_seg or (effective_start, win_end_dt)
        else:
            seg_start, seg_end = effective_start, win_end_dt

        span_mins = max(0, int((seg_end - seg_start).total_seconds() // 60))
        offset_mins = random.randint(1, span_mins) if (randomize and span_mins >= 1) else 0
        chosen_local = (seg_start + timedelta(minutes=offset_mins)).replace(second=0, microsecond=0)
        break

    if chosen_local is None:
        fallback_date = scan_start_date + timedelta(days=14)
        offset_mins = random.randint(1, 59) if randomize else 0
        chosen_local = datetime.combine(fallback_date, win_start_t, tzinfo=tz) + timedelta(minutes=offset_mins)

    recommended_utc = chosen_local.astimezone(timezone.utc)
    tz_abbr = chosen_local.tzname() or tz_name
    return {
        "account_id": account_id,
        "recommended_at": recommended_utc.isoformat(),
        "local_display": f"{chosen_local.strftime('%Y-%m-%d %H:%M')} {tz_abbr}",
        "timezone": tz_name,
        "window_label": f"{win_start_str}–{win_end_str}",
        "posts_per_day": posts_per_day,
        "jitter_minutes": offset_mins,
        "min_gap_minutes": min_gap_minutes,
    }


@router.get("/calendar")
def get_publish_calendar(
    days: int = Query(default=7, ge=3, le=14),
    db: Session = Depends(get_db),
) -> dict:
    """PRD-v5.1 PG-09 & P0-1/P0-2: 按账号本地时区归日返回排期日历、PR 目标/实际占比与排期策略。"""
    now_utc = datetime.now(timezone.utc)
    accounts = list(db.scalars(select(Account).order_by(Account.created_at.asc())).all())
    primary_tz = _safe_zone(accounts[0].timezone if accounts else "America/New_York")
    start_day = now_utc.astimezone(primary_tz).date()
    date_columns = [(start_day + timedelta(days=i)).isoformat() for i in range(days)]

    week_ago = now_utc - timedelta(days=7)
    end_dt = now_utc + timedelta(days=days + 2)

    tasks = list(
        db.scalars(
            select(PublishTask)
            .where(PublishTask.scheduled_at >= week_ago, PublishTask.scheduled_at <= end_dt)
            .order_by(PublishTask.scheduled_at.asc())
        ).all()
    )
    enriched = [_enrich_task(db, t) for t in tasks]

    personas = list(db.scalars(select(Persona)).all())
    persona_by_acc: dict[str, Persona] = {}
    for p in personas:
        if p.account_id and p.account_id not in persona_by_acc:
            persona_by_acc[p.account_id] = p

    lanes = []
    for acc in accounts:
        acc_tz = _safe_zone(acc.timezone)
        acc_cfg = {**DEFAULT_SCHEDULE_CONFIG, **(acc.schedule_config or {})}
        acc_persona = persona_by_acc.get(acc.id)
        pr_target = float(acc_persona.pr_ratio_cap) if (acc_persona and acc_persona.pr_ratio_cap is not None) else 0.20

        acc_tasks = [t for t in enriched if t.account_id == acc.id]
        pr_count = sum(1 for t in acc_tasks if t.candidate_post_type == "PR贴" and t.status not in {"EXPIRED", "DELETED"})
        daily_count = sum(1 for t in acc_tasks if t.candidate_post_type != "PR贴" and t.status not in {"EXPIRED", "DELETED"})
        total = pr_count + daily_count
        pr_ratio = round(pr_count / total, 2) if total > 0 else 0.0

        by_date: dict[str, list[dict]] = {d: [] for d in date_columns}
        for t in acc_tasks:
            sched_utc = t.scheduled_at.replace(tzinfo=timezone.utc) if t.scheduled_at.tzinfo is None else t.scheduled_at.astimezone(timezone.utc)
            local_dt = sched_utc.astimezone(acc_tz)
            d_str = local_dt.date().isoformat()
            if d_str in by_date:
                item = t.model_dump(mode="json")
                item["local_time_display"] = f"{local_dt.strftime('%H:%M')} {local_dt.tzname() or acc.timezone}"
                by_date[d_str].append(item)

        lanes.append(
            {
                "account_id": acc.id,
                "handle": acc.handle,
                "display_name": acc.display_name,
                "role": acc.role,
                "status": acc.status,
                "timezone": acc.timezone,
                "schedule_config": acc_cfg,
                "weekly_daily_posts": daily_count,
                "weekly_pr_posts": pr_count,
                "weekly_pr_ratio": pr_ratio,
                "pr_ratio_target": pr_target,
                "pr_ratio_actual": pr_ratio,
                "tasks_by_date": by_date,
            }
        )

    return {"dates": date_columns, "lanes": lanes}


@router.get("/tasks", response_model=list[PublishTaskDetailOut])
def list_publish_tasks(
    task_status: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
) -> list[PublishTaskDetailOut]:
    """列出排期与历史发布任务（附带正文摘要与账号信息）。"""
    stmt = select(PublishTask).order_by(PublishTask.scheduled_at.desc(), PublishTask.created_at.desc())
    if task_status:
        stmt = stmt.where(PublishTask.status == task_status)
    tasks = list(db.scalars(stmt).all())
    return [_enrich_task(db, t) for t in tasks]


@router.patch("/tasks/{task_id}", response_model=PublishTaskDetailOut, dependencies=[require_roles("admin", "reviewer")])
def update_publish_task(
    task_id: str,
    req: PublishTaskUpdateRequest,
    db: Session = Depends(get_db),
) -> PublishTaskDetailOut:
    """修改未发布任务的排期时间或目标发布账号。"""
    task = db.get(PublishTask, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"PublishTask '{task_id}' not found")
    if task.status in {"PUBLISHED", "DELETED"} or task.is_deleted:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="已发布或已删除的任务不可修改排期")

    if req.scheduled_at is not None:
        task.scheduled_at = req.scheduled_at
    if req.account_id is not None:
        if db.get(Account, req.account_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Account '{req.account_id}' not found")
        cand = db.get(Candidate, task.candidate_id) if task.candidate_id else None
        if cand is not None:
            try:
                validate_persona_account_binding(
                    db, cand, req.account_id, allow_mismatch=req.allow_account_mismatch
                )
            except ValueError as exc:
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
        task.account_id = req.account_id
    if task.status == "FAILED":
        task.status = "SCHEDULED"
        task.error_message = None

    db.commit()
    db.refresh(task)
    return _enrich_task(db, task)


@router.delete("/tasks/{task_id}", status_code=status.HTTP_200_OK)
def delete_publish_task(
    task_id: str,
    request: Request,
    actor: AuthUser = require_permissions("publish:cancel"),
    db: Session = Depends(get_db),
) -> dict:
    """取消/删除未发布的排期任务（写入不可变审计日志）。"""
    task = db.get(PublishTask, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"PublishTask '{task_id}' not found")
    if task.status in {"PUBLISHED", "DELETED"} or task.is_deleted:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="已发布或已删除的任务不可物理删除，以保护历史归因与删帖审计记录",
        )

    db.delete(task)
    record_audit_event(
        db,
        actor=actor,
        action="publish.cancel",
        resource_type="publish_task",
        resource_id=task_id,
        status="warning",
        summary=f"取消排期发布任务 {task_id}",
        request=request,
    )
    db.commit()
    return {"deleted": True, "task_id": task_id}


@router.post("/tasks/{task_id}/execute", response_model=PublishTaskDetailOut)
def trigger_publish_task(
    task_id: str,
    request: Request,
    actor: AuthUser = require_permissions("publish:execute_now"),
    db: Session = Depends(get_db),
) -> PublishTaskDetailOut:
    """执行指定发布任务（走官方 Threads Graph API 两段式发布，并写入不可变审计日志）。"""

    try:
        task = execute_publish_task(db, task_id)
        record_audit_event(
            db,
            actor=actor,
            action="publish.execute_now",
            resource_type="publish_task",
            resource_id=task.id,
            status="success" if task.status == "PUBLISHED" else "warning",
            summary=f"手动触发发布任务 {task.id}，执行结果：{task.status}",
            after={"status": task.status, "threads_post_id": task.threads_post_id},
            request=request,
            commit=True,
        )
        return _enrich_task(db, task)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post("/tasks/{task_id}/enqueue", status_code=status.HTTP_202_ACCEPTED)
def enqueue_publish_task_async(
    task_id: str,
    request: Request,
    actor: AuthUser = require_permissions("publish:execute_now"),
    db: Session = Depends(get_db),
) -> dict:
    """异步投递发布任务至持久化队列（立即返回 202 + job_id，由 publish worker 原子领取并执行）。"""
    from app.services.job_queue import enqueue_job

    task = db.get(PublishTask, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"PublishTask '{task_id}' not found")
    if task.is_deleted or task.status == "DELETED":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="已删除帖子不可重新发布")

    job, created = enqueue_job(
        db,
        job_type="publish",
        payload={"publish_task_id": task.id},
        idempotency_key=f"manual-pub:{task.id}:{task.retry_count}",
        created_by_user_id=actor.id,
        commit=False,
    )
    record_audit_event(
        db,
        actor=actor,
        action="publish.enqueue",
        resource_type="publish_task",
        resource_id=task.id,
        summary=f"异步投递发布任务 {task.id} 至队列（job_id={job.id}）",
        after={"job_id": job.id, "deduplicated": not created},
        request=request,
        commit=True,
    )
    return {"job_id": job.id, "task_id": task.id, "status": job.status, "deduplicated": not created}
