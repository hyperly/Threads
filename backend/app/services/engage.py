from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.account import Account, Persona
from app.models.brand import Brand
from app.models.candidate import Candidate
from app.models.market import MarketPack
from app.models.memory_engage import PostComment, PostMemory
from app.models.publish import PublishTask
from app.schemas.memory_engage import DeletePostResponse
from app.services.llm_provider import LLMProvider, get_llm_provider
from app.services.memory import record_post_memory
from app.services.quality_gate import detect_ai_flavor_11_items
from app.services.threads_publisher import GRAPH_BASE_URL, _raise_safe_graph_error

# PRD-v5.1 DATA-5 / Appendix A.2 audience skepticism keywords
SKEPTICISM_KEYWORDS: tuple[str, ...] = (
    "fake",
    "this is an ad",
    "scripted",
    "bot",
    "ai written",
    "written by ai",
    "sounds like ai",
    "假的",
    "广告",
    "广子",
    "软广",
)
_SKEPTIC_WORD_RE = re.compile(r"\b(ad|ai|fake|bot|scripted)\b", re.IGNORECASE)
_ASKING_WHERE_MET_RE = re.compile(
    r"(where did you (guys )?meet|which app|what app|在哪认识|什么软件|哪个app)",
    re.IGNORECASE,
)


def detect_comment_skepticism(text: str, market_pack: MarketPack | None = None) -> bool:
    lowered = text.lower()
    if any(kw in lowered for kw in SKEPTICISM_KEYWORDS):
        return True
    if market_pack and market_pack.skepticism_keywords:
        for raw_kw in market_pack.skepticism_keywords:
            kw = str(raw_kw or "").strip()
            if not kw:
                continue
            if kw.isascii() and len(kw) <= 3 and kw.isalpha():
                if re.search(rf"\b{re.escape(kw)}\b", text, re.IGNORECASE):
                    return True
            elif kw.lower() in lowered:
                return True
    return bool(_SKEPTIC_WORD_RE.search(text))


def _check_reply_qc(
    db: Session,
    reply_text: str,
    persona: Persona | None,
    brand: Brand | None,
) -> tuple[bool, list[str]]:
    """ENGAGE-2: Run QC-1 (AI flavor) & QC-3 (brand banned phrases / competitors) on reply."""

    issues: list[str] = []
    market_pack = db.get(MarketPack, brand.market) if (brand and brand.market) else None
    score_100, _, flagged = detect_ai_flavor_11_items(reply_text, persona, market_pack)
    if score_100 > 40:
        issues.append(f"QC-1 AI 味偏高 ({score_100}/100): {', '.join(flagged)}")

    lowered = reply_text.lower()
    if brand:
        for comp in brand.forbidden_competitors or []:
            if comp and re.search(rf"\b{re.escape(comp)}\b", reply_text, re.IGNORECASE):
                issues.append(f"QC-3 命中竞品禁用词 '{comp}'")
        for bp in brand.banned_phrases or []:
            if bp and bp.lower() in lowered:
                issues.append(f"QC-3 命中品牌禁用话术 '{bp}'")

    if len(reply_text.strip()) > 500:
        issues.append("超过 500 字符上限")

    return len(issues) == 0, issues


def sync_post_comments(
    db: Session,
    publish_task_id: str,
    *,
    dry_run: bool | None = None,
    http_client: httpx.Client | None = None,
) -> list[PostComment]:
    """ENGAGE-1: Fetch new comments under our published post and flag skepticism (DATA-5)."""

    task = db.get(PublishTask, publish_task_id)
    if task is None:
        raise KeyError(f"PublishTask '{publish_task_id}' not found")
    if not task.threads_post_id:
        raise ValueError("该任务尚未发布（缺少 threads_post_id），无法同步评论")

    use_dry_run = settings.threads_publish_dry_run if dry_run is None else dry_run

    if use_dry_run:
        raw_comments = [
            {
                "id": f"cmt_{task.threads_post_id}_1",
                "username": "curious_reader_ny",
                "text": "wait this is actually so cute, where did you guys meet?",
            },
            {
                "id": f"cmt_{task.threads_post_id}_2",
                "username": "skeptic_99",
                "text": "idk this feels a bit scripted or like an ad tbh",
            },
        ]
    else:
        account = db.get(Account, task.account_id) if task.account_id else None
        if account is None or not account.oauth_access_token:
            raise ValueError("缺少有效 Threads Account OAuth Token")
        client = http_client or httpx.Client(timeout=20.0)
        close_after = http_client is None
        try:
            resp = client.get(
                f"{GRAPH_BASE_URL}/v1.0/{task.threads_post_id}/replies",
                params={
                    "fields": "id,text,username,timestamp",
                    "access_token": account.oauth_access_token,
                },
            )
            _raise_safe_graph_error(resp)
            raw_comments = list(resp.json().get("data", []))
        finally:
            if close_after:
                client.close()

    existing_ids = set(
        db.scalars(
            select(PostComment.threads_comment_id).where(PostComment.publish_task_id == task.id)
        ).all()
    )

    acc_for_market = db.get(Account, task.account_id) if task.account_id else None
    brand_for_market = db.get(Brand, acc_for_market.brand_id) if (acc_for_market and acc_for_market.brand_id) else None
    market_pack = db.get(MarketPack, brand_for_market.market) if (brand_for_market and brand_for_market.market) else None

    created: list[PostComment] = []
    for item in raw_comments:
        cid = str(item.get("id") or "").strip()
        text = str(item.get("text") or "").strip()
        if not cid or not text or cid in existing_ids:
            continue
        comment = PostComment(
            publish_task_id=task.id,
            account_id=task.account_id,
            threads_post_id=task.threads_post_id,
            threads_comment_id=cid,
            author_username=str(item.get("username") or "threads_user"),
            comment_text=text,
            is_skepticism=detect_comment_skepticism(text, market_pack),
            status="PENDING",
        )
        db.add(comment)
        existing_ids.add(cid)
        created.append(comment)

    db.commit()
    for c in created:
        db.refresh(c)
    return created


def generate_reply_draft(
    db: Session,
    comment_id: str,
    *,
    llm_provider: LLMProvider | None = None,
) -> PostComment:
    """ENGAGE-2 & ENGAGE-4: Draft a persona-aligned reply via LLMProvider (referencing post & comment_angles)."""

    comment = db.get(PostComment, comment_id)
    if comment is None:
        raise KeyError(f"PostComment '{comment_id}' not found")

    task = db.get(PublishTask, comment.publish_task_id) if comment.publish_task_id else None
    cand = db.get(Candidate, task.candidate_id) if (task and task.candidate_id) else None
    account = db.get(Account, comment.account_id) if comment.account_id else None
    persona = (
        db.get(Persona, cand.persona_id)
        if (cand and cand.persona_id)
        else (db.scalar(select(Persona).where(Persona.account_id == account.id)) if account else None)
    )
    brand = (
        db.get(Brand, account.brand_id)
        if (account and account.brand_id)
        else (db.get(Brand, persona.brand_id) if (persona and persona.brand_id) else None)
    )

    provider = llm_provider or get_llm_provider()
    draft = provider.draft_comment_reply(
        post_body=cand.body if cand else "",
        comment_text=comment.comment_text,
        is_skepticism=bool(comment.is_skepticism),
        asking_where_met=bool(_ASKING_WHERE_MET_RE.search(comment.comment_text)),
        comment_angles=list(cand.comment_angles or []) if cand else [],
        brand=brand,
        persona=persona,
    )

    qc_passed, qc_issues = _check_reply_qc(db, draft, persona, brand)
    comment.reply_draft = draft
    comment.reply_qc_passed = qc_passed
    comment.reply_qc_issues = qc_issues
    if comment.status == "PENDING":
        comment.status = "DRAFT_READY"

    db.commit()
    db.refresh(comment)
    return comment


def approve_and_send_reply(
    db: Session,
    comment_id: str,
    *,
    reply_text: str,
    approved_by: str = "operator",
    dry_run: bool | None = None,
    http_client: httpx.Client | None = None,
) -> PostComment:
    """ENGAGE-3: Human approves reply -> QC check -> send via Threads API -> write to PostMemory."""

    comment = db.get(PostComment, comment_id)
    if comment is None:
        raise KeyError(f"PostComment '{comment_id}' not found")
    if comment.status == "REPLIED" and comment.replied_threads_id:
        return comment

    account = db.get(Account, comment.account_id) if comment.account_id else None
    persona = db.scalar(select(Persona).where(Persona.account_id == account.id)) if account else None
    brand = (
        db.get(Brand, account.brand_id)
        if (account and account.brand_id)
        else (db.get(Brand, persona.brand_id) if (persona and persona.brand_id) else None)
    )

    qc_passed, qc_issues = _check_reply_qc(db, reply_text, persona, brand)
    comment.reply_draft = reply_text
    comment.reply_qc_passed = qc_passed
    comment.reply_qc_issues = qc_issues
    if not qc_passed:
        db.commit()
        raise ValueError(f"回复未通过 QC 检测：{'; '.join(qc_issues)}")

    use_dry_run = settings.threads_publish_dry_run if dry_run is None else dry_run
    if use_dry_run:
        replied_id = f"dry_reply_{uuid.uuid4().hex[:10]}"
    else:
        if account is None or not account.oauth_access_token:
            raise ValueError("缺少有效 Threads Account OAuth Token")
        client = http_client or httpx.Client(timeout=30.0)
        close_after = http_client is None
        try:
            create_resp = client.post(
                f"{GRAPH_BASE_URL}/v1.0/me/threads",
                data={
                    "media_type": "TEXT",
                    "text": reply_text,
                    "reply_to_id": comment.threads_comment_id,
                    "access_token": account.oauth_access_token,
                },
            )
            _raise_safe_graph_error(create_resp)
            container_id = str(create_resp.json()["id"])
            pub_resp = client.post(
                f"{GRAPH_BASE_URL}/v1.0/me/threads_publish",
                data={"creation_id": container_id, "access_token": account.oauth_access_token},
            )
            _raise_safe_graph_error(pub_resp)
            replied_id = str(pub_resp.json()["id"])
        finally:
            if close_after:
                client.close()

    now = datetime.now(timezone.utc)
    comment.status = "REPLIED"
    comment.approved_by = approved_by
    comment.approved_at = now
    comment.replied_threads_id = replied_id
    comment.replied_at = now

    # ENGAGE-3: Write approved reply into PostMemory
    if account is not None:
        record_post_memory(
            db,
            account_id=account.id,
            persona_id=persona.id if persona else None,
            publish_task_id=comment.publish_task_id,
            threads_post_id=replied_id,
            source_type="REPLY",
            body=reply_text,
            commit=False,
        )

    db.commit()
    db.refresh(comment)
    return comment


def delete_published_post(
    db: Session,
    publish_task_id: str,
    *,
    reason: str,
    confirm: bool,
    dry_run: bool | None = None,
    http_client: httpx.Client | None = None,
) -> DeletePostResponse:
    """ENGAGE-5: Delete a published post after reason + secondary confirmation; mark memory as deleted."""

    if not confirm:
        raise ValueError("ENGAGE-5 要求二次确认（confirm=true）后方可执行删帖")

    task = db.get(PublishTask, publish_task_id)
    if task is None:
        raise KeyError(f"PublishTask '{publish_task_id}' not found")
    if task.is_deleted or task.status == "DELETED":
        raise ValueError("该帖子已执行过删除操作")
    if task.status != "PUBLISHED" or not task.threads_post_id:
        raise ValueError("仅已发布（PUBLISHED）的帖子可执行删帖")

    use_dry_run = settings.threads_publish_dry_run if dry_run is None else dry_run
    if not use_dry_run:
        account = db.get(Account, task.account_id) if task.account_id else None
        if account is None or not account.oauth_access_token:
            raise ValueError("缺少有效 Threads Account OAuth Token")
        client = http_client or httpx.Client(timeout=20.0)
        close_after = http_client is None
        try:
            resp = client.delete(
                f"{GRAPH_BASE_URL}/v1.0/{task.threads_post_id}",
                params={"access_token": account.oauth_access_token},
            )
            _raise_safe_graph_error(resp)
        finally:
            if close_after:
                client.close()

    now = datetime.now(timezone.utc)
    task.is_deleted = True
    task.status = "DELETED"
    task.deleted_reason = reason
    task.deleted_at = now

    # Mark matching PostMemory rows as deleted (still participate in MEM-4 contradiction checks!)
    memories = list(
        db.scalars(
            select(PostMemory).where(
                (PostMemory.publish_task_id == task.id)
                | (PostMemory.threads_post_id == task.threads_post_id)
            )
        ).all()
    )
    for mem in memories:
        mem.is_deleted = True
        mem.deleted_reason = reason
        mem.deleted_at = now

    db.commit()
    return DeletePostResponse(
        publish_task_id=task.id,
        threads_post_id=task.threads_post_id,
        status=task.status,
        deleted_reason=reason,
        deleted_at=now,
        memory_marked_deleted=len(memories) > 0,
    )
