from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models.account import Account
from app.models.candidate import Candidate
from app.models.publish import PublishTask
from app.schemas.review import PublishTaskCreateRequest, PublishTaskOut
from app.services.threads_publisher import execute_publish_task, fetch_threads_recent_posts, verify_threads_profile

router = APIRouter(prefix="/publish", tags=["publish"])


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
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Threads API 校验失败: {exc}") from exc

    username = profile.get("username")
    if username:
        account = db.scalar(select(Account).where(Account.handle.in_([f"@{username}", username])))
        if account is not None:
            account.display_name = profile.get("name") or account.display_name
            account.avatar_url = profile.get("threads_profile_picture_url")
            db.commit()

    return {"profile": profile, "recent_posts_count": len(recent_posts), "recent_posts": recent_posts}


@router.post("/tasks", response_model=PublishTaskOut, status_code=status.HTTP_201_CREATED)
def create_publish_task(
    req: PublishTaskCreateRequest,
    db: Session = Depends(get_db),
) -> PublishTask:
    """创建定时/立即发布任务（PUB-2）。"""

    cand = db.get(Candidate, req.candidate_id)
    if cand is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Candidate '{req.candidate_id}' not found")
    if cand.review_status != "APPROVED":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Candidate 状态为 '{cand.review_status}'，必须先通过人工审核才能创建发布任务",
        )

    task = PublishTask(
        candidate_id=cand.id,
        account_id=cand.account_id,
        scheduled_at=req.scheduled_at or datetime.now(timezone.utc),
        status="SCHEDULED",
    )
    db.add(task)
    db.commit()
    db.refresh(task)

    if req.execute_immediately:
        task = execute_publish_task(db, task.id)
    return task


@router.get("/tasks", response_model=list[PublishTaskOut])
def list_publish_tasks(
    task_status: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
) -> list[PublishTask]:
    stmt = select(PublishTask).order_by(PublishTask.created_at.desc())
    if task_status:
        stmt = stmt.where(PublishTask.status == task_status)
    return list(db.scalars(stmt).all())


@router.post("/tasks/{task_id}/execute", response_model=PublishTaskOut)
def trigger_publish_task(task_id: str, db: Session = Depends(get_db)) -> PublishTask:
    """执行指定发布任务（走官方 Threads Graph API 两段式发布）。"""

    try:
        return execute_publish_task(db, task_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
