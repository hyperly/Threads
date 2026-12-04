import random
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models.account import Account, Persona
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


@router.get("/accounts/verify")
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


@router.post("/tasks", response_model=PublishTaskDetailOut, status_code=status.HTTP_201_CREATED)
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


@router.get("/recommend-slot")
def recommend_publish_slot(
    account_id: str = Query(...),
    min_gap_minutes: int = Query(default=120, ge=30, le=1440),
    db: Session = Depends(get_db),
) -> dict:
    """PRD-v5.1 SCHED-1 & SCHED-3: 按最小间隔与随机偏移推荐下一个非整点发布时间。"""
    now = datetime.now(timezone.utc)
    existing = list(
        db.scalars(
            select(PublishTask)
            .where(
                PublishTask.account_id == account_id,
                PublishTask.status.in_(["SCHEDULED", "PUBLISHED"]),
                PublishTask.scheduled_at >= now - timedelta(hours=24),
            )
            .order_by(PublishTask.scheduled_at.asc())
        ).all()
    )
    candidate_slot = (now + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
    for _ in range(48):
        conflict = False
        for t in existing:
            t_dt = t.scheduled_at.replace(tzinfo=timezone.utc) if t.scheduled_at.tzinfo is None else t.scheduled_at.astimezone(timezone.utc)
            if abs((candidate_slot - t_dt).total_seconds()) < min_gap_minutes * 60:
                conflict = True
                break
        if not conflict:
            break
        candidate_slot += timedelta(minutes=min_gap_minutes)

    jitter = random.choice([-7, -5, -3, 4, 6, 8, 11])
    recommended = candidate_slot + timedelta(minutes=jitter)
    return {
        "account_id": account_id,
        "recommended_at": recommended.isoformat(),
        "jitter_minutes": jitter,
        "min_gap_minutes": min_gap_minutes,
    }


@router.get("/calendar")
def get_publish_calendar(
    days: int = Query(default=7, ge=3, le=14),
    db: Session = Depends(get_db),
) -> dict:
    """PRD-v5.1 PG-09 & SCHED-2: 按账号分泳道返回排期日历与本周日常帖/PR 帖比例。"""
    now = datetime.now(timezone.utc)
    start_day = now.date()
    date_columns = [(start_day + timedelta(days=i)).isoformat() for i in range(days)]

    accounts = list(db.scalars(select(Account).order_by(Account.created_at.asc())).all())
    week_ago = now - timedelta(days=7)
    end_dt = now + timedelta(days=days + 1)

    tasks = list(
        db.scalars(
            select(PublishTask)
            .where(PublishTask.scheduled_at >= week_ago, PublishTask.scheduled_at <= end_dt)
            .order_by(PublishTask.scheduled_at.asc())
        ).all()
    )
    enriched = [_enrich_task(db, t) for t in tasks]

    lanes = []
    for acc in accounts:
        acc_tasks = [t for t in enriched if t.account_id == acc.id]
        pr_count = sum(1 for t in acc_tasks if t.candidate_post_type == "PR贴" and t.status != "EXPIRED")
        daily_count = sum(1 for t in acc_tasks if t.candidate_post_type != "PR贴" and t.status != "EXPIRED")
        total = pr_count + daily_count
        pr_ratio = round(pr_count / total, 2) if total > 0 else 0.0

        by_date: dict[str, list[dict]] = {d: [] for d in date_columns}
        for t in acc_tasks:
            d_str = t.scheduled_at.date().isoformat()
            if d_str in by_date:
                by_date[d_str].append(t.model_dump(mode="json"))

        lanes.append(
            {
                "account_id": acc.id,
                "handle": acc.handle,
                "display_name": acc.display_name,
                "role": acc.role,
                "status": acc.status,
                "weekly_daily_posts": daily_count,
                "weekly_pr_posts": pr_count,
                "weekly_pr_ratio": pr_ratio,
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


@router.patch("/tasks/{task_id}", response_model=PublishTaskDetailOut)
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
def delete_publish_task(task_id: str, db: Session = Depends(get_db)) -> dict:
    """取消/删除未发布的排期任务。"""
    task = db.get(PublishTask, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"PublishTask '{task_id}' not found")
    if task.status in {"PUBLISHED", "DELETED"} or task.is_deleted:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="已发布或已删除的任务不可物理删除，以保护历史归因与删帖审计记录",
        )

    db.delete(task)
    db.commit()
    return {"deleted": True, "task_id": task_id}


@router.post("/tasks/{task_id}/execute", response_model=PublishTaskDetailOut)
def trigger_publish_task(task_id: str, db: Session = Depends(get_db)) -> PublishTaskDetailOut:
    """执行指定发布任务（走官方 Threads Graph API 两段式发布）。"""

    try:
        task = execute_publish_task(db, task_id)
        return _enrich_task(db, task)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
