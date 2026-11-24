from __future__ import annotations

import hashlib
from datetime import date, datetime, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.models.account import Account
from app.models.candidate import Candidate
from app.models.case import CaseAdmissionAudit, CaseElement, ReferenceCase
from app.models.publish import ElementFeedback, PublishTask
from app.schemas.analytics import (
    CaseReviewConclusionRequest,
    CaseReviewConclusionResponse,
    ElementAnalyticsBoard,
    ElementAnalyticsItem,
    ElementFeedbackOut,
    InsightsBatchResult,
    SkepticismReportRequest,
    SkepticismReportResponse,
)

GRAPH_BASE_URL = "https://graph.threads.net"
INSIGHTS_AGE_MILESTONES = (1, 3, 7)  # PUB-3: D1, D3, D7
INSIGHTS_METRICS = "views,likes,replies,reposts,quotes"


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _deterministic_mock_insights(threads_post_id: str, post_age_days: int) -> dict[str, int]:
    """Generate realistic monotonic D1 -> D3 -> D7 lifetime metrics in dry-run mode."""

    seed_int = int(hashlib.sha256(threads_post_id.encode()).hexdigest()[:8], 16)
    base_views = 400 + (seed_int % 2200)
    multiplier = {1: 1.0, 3: 1.8, 7: 2.5}.get(post_age_days, 1.0)
    views = int(base_views * multiplier)
    likes = max(5, int(views * (0.04 + (seed_int % 4) * 0.01)))
    replies = max(1, int(likes * 0.18))
    reposts = max(0, int(likes * 0.12))
    quotes = max(0, int(likes * 0.05))
    return {
        "views": views,
        "likes": likes,
        "replies": replies,
        "reposts": reposts,
        "quotes": quotes,
    }


def _fetch_post_insights_from_graph(
    threads_post_id: str,
    access_token: str,
    *,
    http_client: httpx.Client | None = None,
) -> dict[str, int]:
    """Call Threads Official Insights API (Architecture §3.7)."""

    client = http_client or httpx.Client(timeout=15.0)
    close_after = http_client is None
    try:
        resp = client.get(
            f"{GRAPH_BASE_URL}/v1.0/{threads_post_id}/insights",
            params={"metric": INSIGHTS_METRICS, "access_token": access_token},
        )
        resp.raise_for_status()
        raw_data = resp.json().get("data", [])
        metrics = {"views": 0, "likes": 0, "replies": 0, "reposts": 0, "quotes": 0}
        for item in raw_data:
            name = item.get("name")
            if name in metrics:
                values = item.get("values") or []
                if values and isinstance(values[0], dict):
                    metrics[name] = int(values[0].get("value", 0))
                elif "total_value" in item and isinstance(item["total_value"], dict):
                    metrics[name] = int(item["total_value"].get("value", 0))
        return metrics
    finally:
        if close_after:
            client.close()


def collect_insights_for_task(
    db: Session,
    publish_task_id: str,
    post_age_days: int,
    *,
    dry_run: bool | None = None,
    http_client: httpx.Client | None = None,
    now: datetime | None = None,
) -> ElementFeedback:
    """PUB-3: Collect and store D1/D3/D7 insights snapshot for a specific published task."""

    now = now or datetime.now(timezone.utc)
    use_dry_run = settings.threads_publish_dry_run if dry_run is None else dry_run

    task = db.get(PublishTask, publish_task_id)
    if task is None:
        raise KeyError(f"PublishTask '{publish_task_id}' not found")
    if task.status != "PUBLISHED" or not task.threads_post_id:
        raise ValueError(f"PublishTask '{publish_task_id}' 尚未发布，无法回收 Insights")

    existing = db.scalar(
        select(ElementFeedback).where(
            ElementFeedback.publish_task_id == task.id,
            ElementFeedback.post_age_days == post_age_days,
        )
    )

    if use_dry_run:
        metrics = _deterministic_mock_insights(task.threads_post_id, post_age_days)
    else:
        account = db.get(Account, task.account_id) if task.account_id else None
        if account is None or not account.oauth_access_token:
            raise ValueError("缺少有效 Threads Account OAuth Token")
        metrics = _fetch_post_insights_from_graph(
            task.threads_post_id, account.oauth_access_token, http_client=http_client
        )

    if existing is not None:
        existing.views = metrics["views"]
        existing.likes = metrics["likes"]
        existing.replies = metrics["replies"]
        existing.reposts = metrics["reposts"]
        existing.quotes = metrics["quotes"]
        existing.fetched_at = now
        fb = existing
    else:
        fb = ElementFeedback(
            publish_task_id=task.id,
            threads_post_id=task.threads_post_id,
            post_age_days=post_age_days,
            views=metrics["views"],
            likes=metrics["likes"],
            replies=metrics["replies"],
            reposts=metrics["reposts"],
            quotes=metrics["quotes"],
            fetched_at=now,
        )
        db.add(fb)

    db.commit()
    db.refresh(fb)
    return fb


def collect_due_insights(
    db: Session,
    *,
    dry_run: bool | None = None,
    http_client: httpx.Client | None = None,
    now: datetime | None = None,
) -> InsightsBatchResult:
    """Cron worker entry: scan all PUBLISHED tasks due for D1/D3/D7 snapshots."""

    now = now or datetime.now(timezone.utc)
    published_tasks = list(
        db.scalars(
            select(PublishTask).where(
                PublishTask.status == "PUBLISHED",
                PublishTask.threads_post_id.is_not(None),
                PublishTask.published_at.is_not(None),
            )
        ).all()
    )

    collected: list[ElementFeedbackOut] = []
    for task in published_tasks:
        pub_at = _as_utc(task.published_at)
        if pub_at is None:
            continue
        elapsed_days = (now - pub_at).total_seconds() / 86400.0
        existing_ages = set(
            db.scalars(
                select(ElementFeedback.post_age_days).where(ElementFeedback.publish_task_id == task.id)
            ).all()
        )
        for age in INSIGHTS_AGE_MILESTONES:
            if elapsed_days >= age and age not in existing_ages:
                fb = collect_insights_for_task(
                    db,
                    task.id,
                    age,
                    dry_run=dry_run,
                    http_client=http_client,
                    now=now,
                )
                collected.append(ElementFeedbackOut.model_validate(fb))

    return InsightsBatchResult(collected_count=len(collected), records=collected)


def record_audience_skepticism(db: Session, req: SkepticismReportRequest) -> SkepticismReportResponse:
    """FB-3: Mark audience skepticism ('AI写的'/'广告'/'假的') on post and its referenced elements."""

    task: PublishTask | None = None
    if req.publish_task_id:
        task = db.get(PublishTask, req.publish_task_id)
    elif req.threads_post_id:
        task = db.scalar(select(PublishTask).where(PublishTask.threads_post_id == req.threads_post_id))

    if task is None or not task.threads_post_id:
        raise KeyError("未找到对应的已发布帖子 (publish_task_id / threads_post_id)")

    feedbacks = list(
        db.scalars(select(ElementFeedback).where(ElementFeedback.publish_task_id == task.id)).all()
    )
    if feedbacks:
        for fb in feedbacks:
            fb.has_audience_skepticism = True
    else:
        db.add(
            ElementFeedback(
                publish_task_id=task.id,
                threads_post_id=task.threads_post_id,
                post_age_days=1,
                has_audience_skepticism=True,
                fetched_at=datetime.now(timezone.utc),
            )
        )

    cand = db.get(Candidate, task.candidate_id) if task.candidate_id else None
    flagged_ids: list[str] = []
    warning_ids: list[str] = []

    if cand is not None:
        seen: set[str] = set()
        for ref in cand.references_data or []:
            eid = ref.get("element_id")
            if not eid or eid in seen:
                continue
            seen.add(eid)
            elem = db.get(CaseElement, eid)
            if elem is not None:
                elem.skeptic_count += 1
                flagged_ids.append(elem.element_id)
                if elem.skeptic_count >= 2:
                    warning_ids.append(elem.element_id)

    db.commit()
    return SkepticismReportResponse(
        threads_post_id=task.threads_post_id,
        flagged_element_ids=flagged_ids,
        warning_triggered_element_ids=warning_ids,
    )


def get_element_analytics_board(db: Session) -> ElementAnalyticsBoard:
    """FB-1 & FB-2: Aggregate latest lifetime insights per published post back to each CaseElement."""

    elements = list(
        db.scalars(
            select(CaseElement)
            .options(selectinload(CaseElement.reference_case))
            .order_by(CaseElement.element_id.asc())
        ).all()
    )

    published_tasks = list(
        db.scalars(
            select(PublishTask).where(
                PublishTask.status == "PUBLISHED",
                PublishTask.threads_post_id.is_not(None),
            )
        ).all()
    )

    # Latest feedback snapshot per publish_task_id (highest post_age_days)
    all_feedbacks = list(db.scalars(select(ElementFeedback)).all())
    latest_fb_by_task: dict[str, ElementFeedback] = {}
    for fb in all_feedbacks:
        if not fb.publish_task_id:
            continue
        prev = latest_fb_by_task.get(fb.publish_task_id)
        if prev is None or fb.post_age_days >= prev.post_age_days:
            latest_fb_by_task[fb.publish_task_id] = fb

    # Map candidate_id -> Candidate
    cand_ids = [t.candidate_id for t in published_tasks if t.candidate_id]
    cands_by_id: dict[str, Candidate] = {}
    if cand_ids:
        for c in db.scalars(select(Candidate).where(Candidate.id.in_(cand_ids))).all():
            cands_by_id[c.id] = c

    # Accumulate metrics per element_id
    stats: dict[str, dict] = {
        e.element_id: {
            "views": 0,
            "likes": 0,
            "replies": 0,
            "reposts": 0,
            "quotes": 0,
            "post_ids": [],
        }
        for e in elements
    }

    skepticism_posts = 0
    for task in published_tasks:
        fb = latest_fb_by_task.get(task.id)
        if fb is not None and fb.has_audience_skepticism:
            skepticism_posts += 1

        cand = cands_by_id.get(task.candidate_id or "")
        if cand is None:
            continue
        seen_eids: set[str] = set()
        for ref in cand.references_data or []:
            eid = ref.get("element_id")
            if not eid or eid in seen_eids or eid not in stats:
                continue
            seen_eids.add(eid)
            if task.threads_post_id:
                stats[eid]["post_ids"].append(task.threads_post_id)
            if fb is not None:
                stats[eid]["views"] += fb.views
                stats[eid]["likes"] += fb.likes
                stats[eid]["replies"] += fb.replies
                stats[eid]["reposts"] += fb.reposts
                stats[eid]["quotes"] += fb.quotes

    items: list[ElementAnalyticsItem] = []
    for elem in elements:
        s = stats[elem.element_id]
        denom = max(elem.use_count, len(s["post_ids"]))
        score = (
            round((s["views"] * 0.1 + s["likes"] * 1.0 + s["replies"] * 2.0) / denom, 2)
            if denom > 0
            else 0.0
        )
        items.append(
            ElementAnalyticsItem(
                element_id=elem.element_id,
                case_id=elem.case_id,
                case_title_zh=elem.reference_case.title_zh if elem.reference_case else "",
                role=elem.role,
                use_count=elem.use_count,
                reject_count=elem.reject_count,
                skeptic_count=elem.skeptic_count,
                skeptic_warning=elem.skeptic_count >= 2,
                pending_constraint_suggestions=list(elem.pending_constraint_suggestions or []),
                published_posts_count=len(s["post_ids"]),
                total_views=s["views"],
                total_likes=s["likes"],
                total_replies=s["replies"],
                total_reposts=s["reposts"],
                total_quotes=s["quotes"],
                element_score=score,
                linked_post_ids=s["post_ids"],
            )
        )

    items.sort(key=lambda x: (-x.element_score, -x.use_count, x.element_id))
    return ElementAnalyticsBoard(
        total_elements=len(items),
        total_published_posts=len(published_tasks),
        skepticism_flagged_posts=skepticism_posts,
        items=items,
    )


def writeback_review_conclusion(
    db: Session,
    case_id: str,
    req: CaseReviewConclusionRequest,
) -> CaseReviewConclusionResponse:
    """FB-4: Write biweekly human review conclusions back into ReferenceCase constraints/usage_scope with audit."""

    case_obj = db.get(ReferenceCase, case_id)
    if case_obj is None:
        raise KeyError(f"ReferenceCase '{case_id}' not found")

    if not req.new_constraints and req.new_usage_scope is None and req.new_insertion is None:
        raise ValueError("FB-4 校验失败：至少需要写入一条新约束或修改 usage_scope / insertion")

    review_dt = req.review_date or date.today()
    evidence_str = ", ".join(req.evidence_post_ids)

    updated_constraints = list(case_obj.constraints or [])
    for c in req.new_constraints:
        text = c.strip()
        if not text:
            continue
        annotated = f"[{review_dt.isoformat()} 复盘 | 依据: {evidence_str}] {text}"
        if annotated not in updated_constraints:
            updated_constraints.append(annotated)

    case_obj.constraints = updated_constraints

    if req.new_usage_scope is not None:
        if case_obj.valence == "负向" and req.new_usage_scope == "主体":
            raise ValueError("CL-7 约束：负向案例不可修改为主体")
        case_obj.usage_scope = req.new_usage_scope

    if req.new_insertion is not None:
        if case_obj.valence == "负向" and req.new_insertion != "禁止":
            raise ValueError("CL-8 约束：负向案例不可修改为允许/有条件植入")
        case_obj.insertion = req.new_insertion

    # Clear resolved pending suggestions on elements
    for eid in req.resolved_element_ids:
        elem = db.get(CaseElement, eid)
        if elem is not None and elem.case_id == case_id:
            elem.pending_constraint_suggestions = []

    audit = CaseAdmissionAudit(
        case_id=case_obj.case_id,
        action="REVIEW_WRITEBACK",
        cl1_passed=True,
        cl1_results=[],
        cl2_answers={
            "review_date": review_dt.isoformat(),
            "evidence_post_ids": req.evidence_post_ids,
            "new_constraints": req.new_constraints,
            "new_usage_scope": req.new_usage_scope,
            "new_insertion": req.new_insertion,
            "summary_note": req.summary_note,
        },
        override_reason=req.summary_note or f"双周复盘写回 ({review_dt.isoformat()})",
        operator=req.operator,
    )
    db.add(audit)
    db.commit()
    db.refresh(case_obj)
    db.refresh(audit)

    return CaseReviewConclusionResponse(
        case_id=case_obj.case_id,
        usage_scope=case_obj.usage_scope,
        insertion=case_obj.insertion,
        constraints=list(case_obj.constraints or []),
        audit_id=audit.id,
    )
