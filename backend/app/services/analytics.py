from __future__ import annotations

import hashlib
from datetime import date, datetime, timedelta, timezone
from statistics import median

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.models.account import Account, Persona
from app.models.candidate import Candidate
from app.models.case import CaseAdmissionAudit, CaseElement, ReferenceCase
from app.models.memory_engage import DailyFollowerSnapshot, PostComment
from app.models.publish import ElementFeedback, PublishTask
from app.services.threads_publisher import (
    DAILY_ACCOUNT_QUOTA,
    _raise_safe_graph_error,
    get_account_circuit_open_until,
)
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
from app.schemas.memory_engage import (
    DailyFollowerOut,
    DailyFollowerRecordRequest,
    OverviewAccountHealth,
    OverviewAccountRatio,
    OverviewAlertItem,
    OverviewDailyTrendPoint,
    OverviewDashboardResponse,
    OverviewScheduledItem,
    PostInsightsSnapshotOut,
    PublishedPostAnalyticsItem,
    PublishedPostsAnalyticsResponse,
)

GRAPH_BASE_URL = "https://graph.threads.net"
INSIGHTS_AGE_MILESTONES = (1, 3, 7)  # PUB-3: D1, D3, D7
INSIGHTS_METRICS = "views,likes,replies,reposts,quotes,shares"  # DATA-2: include shares


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _deterministic_mock_insights(threads_post_id: str, post_age_days: int) -> dict[str, int | None]:
    """Generate realistic monotonic D1 -> D3 -> D7 lifetime metrics in dry-run mode."""

    seed_int = int(hashlib.sha256(threads_post_id.encode()).hexdigest()[:8], 16)
    base_views = 400 + (seed_int % 2200)
    multiplier = {1: 1.0, 3: 1.8, 7: 2.5}.get(post_age_days, 1.0)
    views = int(base_views * multiplier)
    likes = max(5, int(views * (0.04 + (seed_int % 4) * 0.01)))
    replies = max(1, int(likes * 0.18))
    reposts = max(0, int(likes * 0.12))
    quotes = max(0, int(likes * 0.05))
    shares = max(0, int(likes * 0.08))
    return {
        "views": views,
        "likes": likes,
        "replies": replies,
        "reposts": reposts,
        "quotes": quotes,
        "shares": shares,
    }


def _fetch_post_insights_from_graph(
    threads_post_id: str,
    access_token: str,
    *,
    http_client: httpx.Client | None = None,
) -> dict[str, int | None]:
    """Call Threads Official Insights API (Architecture §3.7 & DATA-2: unavailable metrics stay None, not 0)."""

    client = http_client or httpx.Client(timeout=15.0)
    close_after = http_client is None
    try:
        resp = client.get(
            f"{GRAPH_BASE_URL}/v1.0/{threads_post_id}/insights",
            params={"metric": INSIGHTS_METRICS, "access_token": access_token},
        )
        _raise_safe_graph_error(resp)
        raw_data = resp.json().get("data", [])
        # DATA-2: views & shares default to None when not returned by Meta API (never 0)
        metrics: dict[str, int | None] = {
            "views": None,
            "likes": 0,
            "replies": 0,
            "reposts": 0,
            "quotes": 0,
            "shares": None,
        }
        for item in raw_data:
            name = item.get("name")
            if name in metrics:
                values = item.get("values") or []
                if values and isinstance(values[0], dict) and values[0].get("value") is not None:
                    metrics[name] = int(values[0]["value"])
                elif "total_value" in item and isinstance(item["total_value"], dict) and item["total_value"].get("value") is not None:
                    metrics[name] = int(item["total_value"]["value"])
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
        existing.likes = int(metrics["likes"] or 0)
        existing.replies = int(metrics["replies"] or 0)
        existing.reposts = int(metrics["reposts"] or 0)
        existing.quotes = int(metrics["quotes"] or 0)
        existing.shares = metrics["shares"]
        existing.fetched_at = now
        fb = existing
    else:
        fb = ElementFeedback(
            publish_task_id=task.id,
            threads_post_id=task.threads_post_id,
            post_age_days=post_age_days,
            views=metrics["views"],
            likes=int(metrics["likes"] or 0),
            replies=int(metrics["replies"] or 0),
            reposts=int(metrics["reposts"] or 0),
            quotes=int(metrics["quotes"] or 0),
            shares=metrics["shares"],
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
                stats[eid]["views"] += int(fb.views or 0)
                stats[eid]["likes"] += int(fb.likes or 0)
                stats[eid]["replies"] += int(fb.replies or 0)
                stats[eid]["reposts"] += int(fb.reposts or 0)
                stats[eid]["quotes"] += int(fb.quotes or 0)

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


# --- PRD-v5.1 Phase C: DATA-1 Daily Followers, DATA-3~DATA-6 Published Posts & Median Multiplier, PG-01 Overview ---


def record_daily_followers(
    db: Session,
    req: DailyFollowerRecordRequest,
    *,
    http_client: httpx.Client | None = None,
) -> DailyFollowerSnapshot:
    """DATA-1: Record daily follower snapshot for an account (upsert for snapshot_date)."""

    account = db.get(Account, req.account_id)
    if account is None:
        raise KeyError(f"Account '{req.account_id}' not found")

    snap_date = req.snapshot_date or date.today()
    use_dry_run = settings.threads_publish_dry_run if req.dry_run is None else req.dry_run

    followers = req.followers_count
    if followers is None:
        if use_dry_run:
            seed_int = int(hashlib.sha256(f"{account.id}:{snap_date.isoformat()}".encode()).hexdigest()[:8], 16)
            followers = 120 + (seed_int % 480)
        else:
            if not account.oauth_access_token:
                raise ValueError(f"账号 @{account.handle} 缺少 OAuth Token，无法拉取粉丝数")
            client = http_client or httpx.Client(timeout=15.0)
            close_after = http_client is None
            try:
                resp = client.get(
                    f"{GRAPH_BASE_URL}/v1.0/me/threads_insights",
                    params={"metric": "followers_count", "access_token": account.oauth_access_token},
                )
                _raise_safe_graph_error(resp)
                raw = resp.json().get("data", [])
                followers = 0
                for item in raw:
                    if item.get("name") == "followers_count":
                        tv = item.get("total_value") or {}
                        followers = int(tv.get("value", 0))
                        break
            finally:
                if close_after:
                    client.close()

    prev = db.scalar(
        select(DailyFollowerSnapshot)
        .where(
            DailyFollowerSnapshot.account_id == account.id,
            DailyFollowerSnapshot.snapshot_date < snap_date,
        )
        .order_by(DailyFollowerSnapshot.snapshot_date.desc())
        .limit(1)
    )
    delta = (followers - prev.followers_count) if prev is not None else None

    existing = db.scalar(
        select(DailyFollowerSnapshot).where(
            DailyFollowerSnapshot.account_id == account.id,
            DailyFollowerSnapshot.snapshot_date == snap_date,
        )
    )
    if existing is not None:
        existing.followers_count = followers
        existing.delta_followers = delta
        snap = existing
    else:
        snap = DailyFollowerSnapshot(
            account_id=account.id,
            snapshot_date=snap_date,
            followers_count=followers,
            delta_followers=delta,
        )
        db.add(snap)

    db.commit()
    db.refresh(snap)
    return snap


def list_daily_followers(db: Session, account_id: str | None = None, limit: int = 60) -> list[DailyFollowerOut]:
    stmt = select(DailyFollowerSnapshot).order_by(DailyFollowerSnapshot.snapshot_date.desc())
    if account_id:
        stmt = stmt.where(DailyFollowerSnapshot.account_id == account_id)
    rows = list(db.scalars(stmt.limit(limit)).all())
    return [DailyFollowerOut.model_validate(r) for r in rows]


def _engagement_sum(fb: ElementFeedback) -> int:
    return int(fb.likes or 0) + int(fb.replies or 0) + int(fb.reposts or 0) + int(fb.quotes or 0) + int(fb.shares or 0)


def get_published_posts_analytics(
    db: Session,
    *,
    account_id: str | None = None,
    post_type: str | None = None,
    q: str | None = None,
    sort_by: str = "views",
    recent_window: int = 30,
    min_samples: int = 5,
    offset: int = 0,
    limit: int | None = None,
) -> PublishedPostsAnalyticsResponse:
    """DATA-3 ~ DATA-6 (PG-10): Published posts ranked by views with same-age account median multipliers."""

    stmt = select(PublishTask).where(PublishTask.status.in_(["PUBLISHED", "DELETED"]))
    if account_id:
        stmt = stmt.where(PublishTask.account_id == account_id)
    tasks = list(db.scalars(stmt.order_by(PublishTask.published_at.desc())).all())

    accounts_map = {a.id: a for a in db.scalars(select(Account)).all()}
    cand_ids = [t.candidate_id for t in tasks if t.candidate_id]
    cands_map = (
        {c.id: c for c in db.scalars(select(Candidate).where(Candidate.id.in_(cand_ids))).all()}
        if cand_ids
        else {}
    )

    all_fbs = list(db.scalars(select(ElementFeedback)).all())
    fbs_by_task: dict[str, list[ElementFeedback]] = {}
    for fb in all_fbs:
        if fb.publish_task_id:
            fbs_by_task.setdefault(fb.publish_task_id, []).append(fb)
    for lst in fbs_by_task.values():
        lst.sort(key=lambda x: x.post_age_days)

    all_comments = list(db.scalars(select(PostComment)).all())
    comments_by_task: dict[str, list[PostComment]] = {}
    for c in all_comments:
        comments_by_task.setdefault(c.publish_task_id, []).append(c)

    # Precompute recent-window same-age distributions per (account_id, post_age_days)
    recent_tasks_by_acct: dict[str, list[PublishTask]] = {}
    for t in tasks:
        if t.account_id:
            recent_tasks_by_acct.setdefault(t.account_id, []).append(t)
    for aid in recent_tasks_by_acct:
        recent_tasks_by_acct[aid] = recent_tasks_by_acct[aid][:recent_window]

    age_views_pool: dict[tuple[str, int], list[int]] = {}
    age_eng_pool: dict[tuple[str, int], list[int]] = {}
    for aid, acct_tasks in recent_tasks_by_acct.items():
        for t in acct_tasks:
            for fb in fbs_by_task.get(t.id, []):
                if fb.views is not None and fb.views > 0:
                    age_views_pool.setdefault((aid, fb.post_age_days), []).append(fb.views)
                age_eng_pool.setdefault((aid, fb.post_age_days), []).append(_engagement_sum(fb))

    items: list[PublishedPostAnalyticsItem] = []
    for t in tasks:
        acct = accounts_map.get(t.account_id or "")
        cand = cands_map.get(t.candidate_id or "")
        fbs = fbs_by_task.get(t.id, [])
        latest = fbs[-1] if fbs else None

        snaps: list[PostInsightsSnapshotOut] = []
        for fb in fbs:
            eng = _engagement_sum(fb)
            er = round(eng / fb.views, 4) if (fb.views and fb.views > 0) else None
            snaps.append(
                PostInsightsSnapshotOut(
                    post_age_days=fb.post_age_days,
                    views=fb.views,
                    likes=fb.likes,
                    replies=fb.replies,
                    reposts=fb.reposts,
                    quotes=fb.quotes,
                    shares=fb.shares,
                    engagement=eng,
                    engagement_rate=er,
                    fetched_at=fb.fetched_at,
                )
            )

        views_val = latest.views if latest is not None else None
        eng_val = _engagement_sum(latest) if latest is not None else 0
        eng_rate = round(eng_val / views_val, 4) if (views_val and views_val > 0) else None

        views_ratio: float | None = None
        eng_ratio: float | None = None
        sample_count = 0
        sample_insufficient = True

        if latest is not None and t.account_id:
            v_pool = age_views_pool.get((t.account_id, latest.post_age_days), [])
            e_pool = age_eng_pool.get((t.account_id, latest.post_age_days), [])
            sample_count = len(v_pool)
            if sample_count >= min_samples:
                sample_insufficient = False
                v_med = median(v_pool)
                if v_med > 0 and views_val is not None:
                    views_ratio = round(views_val / v_med, 2)
                if len(e_pool) >= min_samples:
                    e_med = median(e_pool)
                    if e_med > 0:
                        eng_ratio = round(eng_val / e_med, 2)

        task_comments = comments_by_task.get(t.id, [])
        pending_c = sum(1 for c in task_comments if c.status in {"PENDING", "DRAFT_READY"})
        skeptic_c = sum(1 for c in task_comments if c.is_skepticism)

        items.append(
            PublishedPostAnalyticsItem(
                publish_task_id=t.id,
                candidate_id=t.candidate_id,
                account_id=t.account_id,
                account_handle=acct.handle if acct else "unknown",
                threads_post_id=t.threads_post_id,
                body=cand.body if cand else "",
                genre=cand.genre if cand else "",
                post_type=cand.post_type if cand else "",
                published_at=t.published_at,
                is_deleted=bool(t.is_deleted or t.status == "DELETED"),
                deleted_reason=t.deleted_reason,
                latest_age_days=latest.post_age_days if latest else None,
                views=views_val,
                engagement=eng_val,
                engagement_rate=eng_rate,
                views_median_ratio=views_ratio,
                engagement_median_ratio=eng_ratio,
                sample_insufficient=sample_insufficient,
                sample_count=sample_count,
                pending_comments_count=pending_c,
                skepticism_comments_count=skeptic_c,
                snapshots=snaps,
            )
        )

    if post_type:
        items = [x for x in items if x.post_type == post_type]
    if q and q.strip():
        ql = q.strip().lower()
        items = [
            x
            for x in items
            if ql in x.body.lower() or ql in x.account_handle.lower() or ql in x.genre.lower()
        ]

    if sort_by == "engagement":
        items.sort(key=lambda x: (-x.engagement, -(x.views or -1)))
    elif sort_by == "published_at":
        items.sort(key=lambda x: (_as_utc(x.published_at) or datetime.min.replace(tzinfo=timezone.utc)), reverse=True)
    else:
        sort_by = "views"
        items.sort(key=lambda x: (-(x.views if x.views is not None else -1), -x.engagement))

    total_posts = len(items)
    if offset > 0 or limit is not None:
        end = (offset + limit) if limit is not None else None
        paged_items = items[offset:end]
    else:
        paged_items = items

    return PublishedPostsAnalyticsResponse(
        sort_by=sort_by,  # type: ignore[arg-type]
        recent_window=recent_window,
        min_samples=min_samples,
        total_posts=total_posts,
        items=paged_items,
    )


def get_overview_dashboard(db: Session, *, trend_days: int = 7) -> OverviewDashboardResponse:
    """Today Overview Dashboard: pending review, schedule, alerts, account health wall, weekly ratios, trends, top posts."""

    trend_days = max(7, min(30, int(trend_days)))
    now = datetime.now(timezone.utc)
    tomorrow_end = now + timedelta(days=2)
    week_ago = now - timedelta(days=7)
    cutoff_24h = now - timedelta(hours=24)

    pending_review = (
        db.scalar(select(func.count(Candidate.id)).where(Candidate.review_status.in_(["DRAFT", "PENDING_REVIEW"])))
        or 0
    )
    pending_comments = (
        db.scalar(select(func.count(PostComment.id)).where(PostComment.status.in_(["PENDING", "DRAFT_READY"]))) or 0
    )
    published_total = (
        db.scalar(select(func.count(PublishTask.id)).where(PublishTask.status == "PUBLISHED")) or 0
    )

    accounts = list(db.scalars(select(Account).order_by(Account.created_at.asc())).all())
    accounts_map = {a.id: a for a in accounts}

    # Persona PR caps per account (defaults to 0.20)
    personas = list(db.scalars(select(Persona)).all())
    pr_cap_by_acct: dict[str, float] = {}
    for p in personas:
        if p.account_id:
            current = pr_cap_by_acct.get(p.account_id)
            cap = float(p.pr_ratio_cap) if p.pr_ratio_cap is not None else 0.20
            pr_cap_by_acct[p.account_id] = max(current, cap) if current is not None else cap

    # Today & tomorrow scheduled tasks
    upcoming_tasks = list(
        db.scalars(
            select(PublishTask)
            .where(
                PublishTask.status == "SCHEDULED",
                PublishTask.scheduled_at >= now - timedelta(hours=1),
                PublishTask.scheduled_at <= tomorrow_end,
            )
            .order_by(PublishTask.scheduled_at.asc())
        ).all()
    )
    upcoming_cand_ids = [t.candidate_id for t in upcoming_tasks if t.candidate_id]
    upcoming_cands = (
        {c.id: c for c in db.scalars(select(Candidate).where(Candidate.id.in_(upcoming_cand_ids))).all()}
        if upcoming_cand_ids
        else {}
    )
    schedule_items = [
        OverviewScheduledItem(
            task_id=t.id,
            account_handle=accounts_map[t.account_id].handle if t.account_id in accounts_map else "unknown",
            scheduled_at=t.scheduled_at,
            status=t.status,
            genre=upcoming_cands[t.candidate_id].genre if t.candidate_id in upcoming_cands else "",
            post_type=upcoming_cands[t.candidate_id].post_type if t.candidate_id in upcoming_cands else "",
            body_preview=(upcoming_cands[t.candidate_id].body[:90] if t.candidate_id in upcoming_cands else ""),
        )
        for t in upcoming_tasks
    ]

    # 24h published counts & 7d failed counts per account for Health Wall
    published_24h_rows = db.execute(
        select(PublishTask.account_id, func.count(PublishTask.id))
        .where(
            PublishTask.status == "PUBLISHED",
            PublishTask.published_at.is_not(None),
            PublishTask.published_at >= cutoff_24h,
        )
        .group_by(PublishTask.account_id)
    ).all()
    published_24h_by_acct: dict[str, int] = {aid: int(cnt) for aid, cnt in published_24h_rows if aid}

    failed_7d_rows = db.execute(
        select(PublishTask.account_id, func.count(PublishTask.id))
        .where(
            PublishTask.status == "FAILED",
            PublishTask.created_at >= week_ago,
        )
        .group_by(PublishTask.account_id)
    ).all()
    failed_7d_by_acct: dict[str, int] = {aid: int(cnt) for aid, cnt in failed_7d_rows if aid}

    # Alerts + Account Health Wall
    alerts: list[OverviewAlertItem] = []
    account_health: list[OverviewAccountHealth] = []
    for a in accounts:
        has_token = bool((a.oauth_access_token or "").strip())
        exp = _as_utc(a.oauth_token_expires_at)
        token_days_left: int | None = None
        if not has_token:
            token_health = "missing"
        elif exp is None:
            token_health = "healthy"
        else:
            delta_sec = (exp - now).total_seconds()
            token_days_left = int(delta_sec // 86400)
            if delta_sec <= 0:
                token_health = "expired"
                token_days_left = 0
            elif delta_sec <= 7 * 86400:
                token_health = "expiring"
            else:
                token_health = "healthy"

        if exp is not None and (exp - now) <= timedelta(days=7):
            days_left = max(0, (exp - now).days)
            alerts.append(
                OverviewAlertItem(
                    severity="error" if days_left <= 1 else "warning",
                    category="TOKEN_EXPIRING",
                    account_handle=a.handle,
                    message=f"账号 @{a.handle} 的授权凭证将在 {days_left} 天内过期，请前往「Threads 账号」或「集成与诊断」刷新授权",
                )
            )

        last_check = _as_utc(a.last_permission_check_at)
        if last_check is None:
            keepalive_status = "never"
        elif (now - last_check) <= timedelta(days=7):
            keepalive_status = "fresh"
        else:
            keepalive_status = "stale"

        circuit_open = get_account_circuit_open_until(a.id, now)
        if circuit_open is not None:
            alerts.append(
                OverviewAlertItem(
                    severity="error",
                    category="CIRCUIT_OPEN",
                    account_handle=a.handle,
                    message=f"账号 @{a.handle} 因接口限流处于熔断保护期，预计 {circuit_open.strftime('%H:%M UTC')} 自动恢复",
                )
            )

        account_health.append(
            OverviewAccountHealth(
                account_id=a.id,
                handle=a.handle,
                display_name=a.display_name,
                avatar_url=a.avatar_url,
                role=a.role or "日常号",
                status=a.status or "ACTIVE",
                timezone=a.timezone or "America/New_York",
                has_token=has_token,
                token_expires_at=exp,
                token_days_left=token_days_left,
                token_health=token_health,  # type: ignore[arg-type]
                last_permission_check_at=last_check,
                keepalive_status=keepalive_status,  # type: ignore[arg-type]
                published_last_24h=published_24h_by_acct.get(a.id, 0),
                daily_quota_limit=DAILY_ACCOUNT_QUOTA,
                circuit_open_until=circuit_open,
                failed_tasks_7d=failed_7d_by_acct.get(a.id, 0),
            )
        )

    failed_tasks = list(
        db.scalars(
            select(PublishTask)
            .where(PublishTask.status == "FAILED")
            .order_by(PublishTask.created_at.desc())
            .limit(5)
        ).all()
    )
    for ft in failed_tasks:
        handle = accounts_map[ft.account_id].handle if ft.account_id in accounts_map else "unknown"
        alerts.append(
            OverviewAlertItem(
                severity="error",
                category="PUBLISH_FAILED",
                account_handle=handle,
                message=f"@{handle} 发布失败：{ft.error_message or '未知错误'}",
            )
        )

    # Weekly daily/PR ratio + latest followers + recent views per account
    posts_analytics = get_published_posts_analytics(db, sort_by="views")
    views_by_acct: dict[str, int] = {}
    for p in posts_analytics.items:
        if p.account_id and p.views:
            views_by_acct[p.account_id] = views_by_acct.get(p.account_id, 0) + p.views

    recent_tasks = list(
        db.scalars(
            select(PublishTask).where(
                PublishTask.status.in_(["SCHEDULED", "PUBLISHED"]),
                PublishTask.scheduled_at >= week_ago,
            )
        ).all()
    )
    rec_cand_ids = [t.candidate_id for t in recent_tasks if t.candidate_id]
    rec_cands = (
        {c.id: c for c in db.scalars(select(Candidate).where(Candidate.id.in_(rec_cand_ids))).all()}
        if rec_cand_ids
        else {}
    )

    account_ratios: list[OverviewAccountRatio] = []
    for a in accounts:
        acct_t = [t for t in recent_tasks if t.account_id == a.id]
        pr_cnt = sum(1 for t in acct_t if (rec_cands.get(t.candidate_id or "") and rec_cands[t.candidate_id].post_type == "PR贴"))
        total_cnt = len(acct_t)
        daily_cnt = total_cnt - pr_cnt
        latest_f = db.scalar(
            select(DailyFollowerSnapshot)
            .where(DailyFollowerSnapshot.account_id == a.id)
            .order_by(DailyFollowerSnapshot.snapshot_date.desc())
            .limit(1)
        )
        account_ratios.append(
            OverviewAccountRatio(
                account_id=a.id,
                handle=a.handle,
                display_name=a.display_name,
                weekly_total=total_cnt,
                weekly_daily_count=daily_cnt,
                weekly_pr_count=pr_cnt,
                weekly_pr_ratio=round(pr_cnt / total_cnt, 2) if total_cnt > 0 else 0.0,
                pr_ratio_cap=round(pr_cap_by_acct.get(a.id, 0.20), 2),
                latest_followers=latest_f.followers_count if latest_f else None,
                followers_delta=latest_f.delta_followers if latest_f else None,
                recent_views_total=views_by_acct.get(a.id, 0),
            )
        )

    # Daily trend series (last `trend_days` UTC dates inclusive)
    today_utc = now.date()
    start_date = today_utc - timedelta(days=trend_days - 1)
    trend_buckets: dict[str, OverviewDailyTrendPoint] = {}
    for offset in range(trend_days):
        d_str = (start_date + timedelta(days=offset)).isoformat()
        trend_buckets[d_str] = OverviewDailyTrendPoint(date=d_str)

    for p in posts_analytics.items:
        if p.is_deleted or p.published_at is None:
            continue
        pub_dt = _as_utc(p.published_at)
        if pub_dt is None:
            continue
        d_str = pub_dt.date().isoformat()
        bucket = trend_buckets.get(d_str)
        if bucket is None:
            continue
        bucket.published_count += 1
        if p.post_type == "PR贴":
            bucket.pr_count += 1
        else:
            bucket.daily_count += 1
        bucket.views += int(p.views or 0)
        bucket.engagement += int(p.engagement or 0)

    follower_snaps = list(
        db.scalars(
            select(DailyFollowerSnapshot).where(DailyFollowerSnapshot.snapshot_date >= start_date)
        ).all()
    )
    for snap in follower_snaps:
        d_str = snap.snapshot_date.isoformat()
        bucket = trend_buckets.get(d_str)
        if bucket is not None and snap.delta_followers is not None:
            bucket.followers_delta += int(snap.delta_followers)

    daily_trends = list(trend_buckets.values())

    return OverviewDashboardResponse(
        pending_review_count=pending_review,
        pending_comments_count=pending_comments,
        published_total_count=published_total,
        trend_days=trend_days,
        today_tomorrow_schedule=schedule_items,
        alerts=alerts,
        account_ratios=account_ratios,
        account_health=account_health,
        daily_trends=daily_trends,
        top_posts_by_views=posts_analytics.items[:5],
    )
