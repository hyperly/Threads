from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import AuthUser, require_roles, resolve_actor_name, resolve_effective_dry_run
from app.models.account import Account
from app.models.candidate import Candidate
from app.models.memory_engage import PostComment, PostMemory
from app.models.publish import PublishTask
from app.schemas.memory_engage import (
    CommentSyncResponse,
    ContradictionCheckRequest,
    ContradictionCheckResponse,
    DeletePostRequest,
    DeletePostResponse,
    InboxCommentItem,
    MemoryImportResponse,
    PostCommentOut,
    PostMemoryCreateRequest,
    PostMemoryOut,
    PostMemoryUpdateRequest,
    ReplyApproveRequest,
)
from app.services.engage import (
    approve_and_send_reply,
    delete_published_post,
    generate_reply_draft,
    sync_post_comments,
)
from app.services.memory import (
    detect_memory_contradictions,
    extract_facts_from_text,
    import_account_history,
    mark_memory_deleted,
    record_post_memory,
)

router = APIRouter(tags=["memory-and-engage"])


# --- MEM Endpoints ---
@router.get("/memory", response_model=list[PostMemoryOut])
def list_memories(
    account_id: str | None = Query(default=None),
    include_deleted: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> list[PostMemoryOut]:
    """MEM-5: 查询账号帖子记忆列表（默认含已删除条目，因仍参与矛盾检测）。"""

    stmt = select(PostMemory).order_by(PostMemory.created_at.desc())
    if account_id:
        stmt = stmt.where(PostMemory.account_id == account_id)
    if not include_deleted:
        stmt = stmt.where(PostMemory.is_deleted.is_(False))
    rows = list(db.scalars(stmt.limit(100)).all())
    return [PostMemoryOut.model_validate(r) for r in rows]


@router.post("/memory", response_model=PostMemoryOut, status_code=status.HTTP_201_CREATED)
def create_memory(
    req: PostMemoryCreateRequest,
    db: Session = Depends(get_db),
) -> PostMemoryOut:
    """MEM-5: 人工新增一条帖子记忆并自动提取事实。"""

    mem = record_post_memory(
        db,
        account_id=req.account_id,
        persona_id=req.persona_id,
        body=req.body,
        storyline_tag=req.storyline_tag,
        source_type=req.source_type,
    )
    return PostMemoryOut.model_validate(mem)


@router.post("/memory/import/{account_id}", response_model=MemoryImportResponse)
def import_history_endpoint(
    account_id: str,
    limit: int = Query(default=10, ge=1, le=50),
    dry_run: bool | None = Query(default=None),
    db: Session = Depends(get_db),
) -> MemoryImportResponse:
    """MEM-1: 从 Threads 官方 API（或 dry-run）导入历史帖子建立记忆。"""

    effective_dry_run = resolve_effective_dry_run(dry_run, db=db)
    try:
        mems = import_account_history(db, account_id, limit=limit, dry_run=effective_dry_run)
        return MemoryImportResponse(
            account_id=account_id,
            imported_count=len(mems),
            memories=[PostMemoryOut.model_validate(m) for m in mems],
        )
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post("/memory/check-contradictions", response_model=ContradictionCheckResponse)
def check_contradictions_endpoint(
    req: ContradictionCheckRequest,
    db: Session = Depends(get_db),
) -> ContradictionCheckResponse:
    """MEM-4: 检查草稿内容是否与账号历史记忆（含已删帖）矛盾。"""

    return detect_memory_contradictions(db, req.account_id, req.draft_body)


@router.patch("/memory/{memory_id}", response_model=PostMemoryOut)
def update_memory(
    memory_id: str,
    req: PostMemoryUpdateRequest,
    db: Session = Depends(get_db),
) -> PostMemoryOut:
    """MEM-5: 人工修正帖子记忆与提取事实。"""

    mem = db.get(PostMemory, memory_id)
    if mem is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="PostMemory not found")
    if req.body is not None:
        mem.body = req.body
        if req.extracted_facts is None:
            mem.extracted_facts = extract_facts_from_text(req.body)
    if req.extracted_facts is not None:
        mem.extracted_facts = req.extracted_facts
    if req.storyline_tag is not None:
        mem.storyline_tag = req.storyline_tag
    db.commit()
    db.refresh(mem)
    return PostMemoryOut.model_validate(mem)


@router.delete("/memory/{memory_id}", response_model=PostMemoryOut)
def soft_delete_memory(
    memory_id: str,
    reason: str = Query(default="人工标记删除"),
    db: Session = Depends(get_db),
) -> PostMemoryOut:
    """MEM-5: 将记忆标为已删除（仍参与矛盾检测）。"""

    try:
        mem = mark_memory_deleted(db, memory_id, reason=reason)
        return PostMemoryOut.model_validate(mem)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


# --- ENGAGE Endpoints ---
@router.get("/engage/comments", response_model=list[InboxCommentItem])
def list_inbox_comments(
    status_filter: str | None = Query(default=None, alias="status"),
    account_id: str | None = Query(default=None),
    only_skepticism: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=300),
    db: Session = Depends(get_db),
) -> list[InboxCommentItem]:
    """互动收件箱：跨帖子汇总评论列表，支持按状态/账号/质疑筛选。"""

    stmt = select(PostComment).order_by(PostComment.created_at.desc())
    if status_filter:
        statuses = [s.strip() for s in status_filter.split(",") if s.strip()]
        if statuses:
            stmt = stmt.where(PostComment.status.in_(statuses))
    if account_id:
        stmt = stmt.where(PostComment.account_id == account_id)
    if only_skepticism:
        stmt = stmt.where(PostComment.is_skepticism.is_(True))

    rows = list(db.scalars(stmt.limit(limit)).all())
    if not rows:
        return []

    task_ids = list({r.publish_task_id for r in rows if r.publish_task_id})
    tasks_map = (
        {t.id: t for t in db.scalars(select(PublishTask).where(PublishTask.id.in_(task_ids))).all()}
        if task_ids
        else {}
    )
    cand_ids = list({t.candidate_id for t in tasks_map.values() if t.candidate_id})
    cands_map = (
        {c.id: c for c in db.scalars(select(Candidate).where(Candidate.id.in_(cand_ids))).all()}
        if cand_ids
        else {}
    )
    acct_ids = list({r.account_id for r in rows if r.account_id} | {t.account_id for t in tasks_map.values() if t.account_id})
    accts_map = (
        {a.id: a for a in db.scalars(select(Account).where(Account.id.in_(acct_ids))).all()}
        if acct_ids
        else {}
    )

    result: list[InboxCommentItem] = []
    for r in rows:
        t = tasks_map.get(r.publish_task_id)
        cand = cands_map.get(t.candidate_id) if (t and t.candidate_id) else None
        acct_id = r.account_id or (t.account_id if t else None)
        acct = accts_map.get(acct_id or "")
        base = PostCommentOut.model_validate(r).model_dump()
        result.append(
            InboxCommentItem(
                **base,
                account_handle=acct.handle if acct else "",
                post_body_preview=(cand.body[:180] if cand else ""),
                post_type=(cand.post_type if cand else ""),
                post_genre=(cand.genre if cand else ""),
            )
        )
    return result


@router.post("/engage/comments/{comment_id}/ignore", response_model=PostCommentOut, dependencies=[require_roles("admin", "reviewer")])
def ignore_comment_endpoint(
    comment_id: str,
    db: Session = Depends(get_db),
) -> PostCommentOut:
    """互动收件箱：将评论标记为已忽略（无需回复）。"""

    comment = db.get(PostComment, comment_id)
    if comment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Comment not found")
    comment.status = "IGNORED"
    db.commit()
    db.refresh(comment)
    return PostCommentOut.model_validate(comment)


@router.get("/engage/posts/{publish_task_id}/comments", response_model=list[PostCommentOut])
def list_post_comments(
    publish_task_id: str,
    db: Session = Depends(get_db),
) -> list[PostCommentOut]:
    """ENGAGE-1: 查看某篇已发布帖子下的评论列表。"""

    rows = list(
        db.scalars(
            select(PostComment)
            .where(PostComment.publish_task_id == publish_task_id)
            .order_by(PostComment.created_at.desc())
        ).all()
    )
    return [PostCommentOut.model_validate(r) for r in rows]


@router.post("/engage/posts/{publish_task_id}/comments/sync", response_model=CommentSyncResponse)
def sync_comments_endpoint(
    publish_task_id: str,
    dry_run: bool | None = Query(default=None),
    db: Session = Depends(get_db),
) -> CommentSyncResponse:
    """ENGAGE-1: 拉取帖子新评论并自动识别观众质疑（DATA-5）。"""

    effective_dry_run = resolve_effective_dry_run(dry_run, db=db)
    try:
        created = sync_post_comments(db, publish_task_id, dry_run=effective_dry_run)
        all_rows = list(
            db.scalars(
                select(PostComment)
                .where(PostComment.publish_task_id == publish_task_id)
                .order_by(PostComment.created_at.desc())
            ).all()
        )
        return CommentSyncResponse(
            publish_task_id=publish_task_id,
            synced_count=len(created),
            skepticism_detected=sum(1 for c in created if c.is_skepticism),
            comments=[PostCommentOut.model_validate(r) for r in all_rows],
        )
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post("/engage/comments/{comment_id}/draft-reply", response_model=PostCommentOut)
def draft_reply_endpoint(
    comment_id: str,
    db: Session = Depends(get_db),
) -> PostCommentOut:
    """ENGAGE-2: 按人设语气生成回复草稿并执行 QC-1/QC-3 检测。"""

    try:
        comment = generate_reply_draft(db, comment_id)
        return PostCommentOut.model_validate(comment)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/engage/comments/{comment_id}/approve-reply", response_model=PostCommentOut)
def approve_reply_endpoint(
    comment_id: str,
    req: ReplyApproveRequest,
    db: Session = Depends(get_db),
    current_user: AuthUser = require_roles("admin", "reviewer"),
) -> PostCommentOut:
    """ENGAGE-3: 人工批准并发送评论回复，同时写入帖子记忆。"""

    effective_dry_run = resolve_effective_dry_run(req.dry_run, db=db)
    actor = resolve_actor_name(current_user, req.approved_by)
    try:
        comment = approve_and_send_reply(
            db,
            comment_id,
            reply_text=req.reply_text,
            approved_by=actor,
            dry_run=effective_dry_run,
        )
        return PostCommentOut.model_validate(comment)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post("/engage/posts/{publish_task_id}/delete", response_model=DeletePostResponse, dependencies=[require_roles("admin", "reviewer")])
def delete_post_endpoint(
    publish_task_id: str,
    req: DeletePostRequest,
    db: Session = Depends(get_db),
) -> DeletePostResponse:
    """ENGAGE-5: 填写原因并二次确认后删除已发布帖子，记忆标为已删除且不再重发。"""

    effective_dry_run = resolve_effective_dry_run(req.dry_run, db=db)
    try:
        return delete_published_post(
            db,
            publish_task_id,
            reason=req.reason,
            confirm=req.confirm,
            dry_run=effective_dry_run,
        )
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
