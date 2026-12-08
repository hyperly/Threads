import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import AuthUser, require_auth, resolve_actor_name, resolve_effective_dry_run
from app.schemas.analytics import (
    CaseReviewConclusionRequest,
    CaseReviewConclusionResponse,
    ElementAnalyticsBoard,
    ElementFeedbackOut,
    InsightsBatchResult,
    InsightsCollectRequest,
    SkepticismReportRequest,
    SkepticismReportResponse,
)
from app.schemas.memory_engage import (
    DailyFollowerOut,
    DailyFollowerRecordRequest,
    OverviewDashboardResponse,
    PublishedPostsAnalyticsResponse,
)
from app.services.analytics import (
    collect_due_insights,
    collect_insights_for_task,
    get_element_analytics_board,
    get_overview_dashboard,
    get_published_posts_analytics,
    list_daily_followers,
    record_audience_skepticism,
    record_daily_followers,
    writeback_review_conclusion,
)
from app.services.threads_publisher import sanitize_error_message

router = APIRouter(tags=["analytics-and-feedback"])


@router.get("/analytics/elements", response_model=ElementAnalyticsBoard)
def get_elements_analytics(db: Session = Depends(get_db)) -> ElementAnalyticsBoard:
    """查询元素级效果看板与复盘数据（FB-1, FB-2）。"""

    return get_element_analytics_board(db)


@router.post("/feedbacks/insights/collect")
def trigger_insights_collection(
    req: InsightsCollectRequest,
    db: Session = Depends(get_db),
) -> dict:
    """触发 Insights 回收（指定单帖或扫描全部到期的 D1/D3/D7 任务，PUB-3）。"""

    effective_dry_run = resolve_effective_dry_run(req.dry_run, db=db)
    try:
        if req.publish_task_id:
            age = req.post_age_days or 1
            fb = collect_insights_for_task(db, req.publish_task_id, age, dry_run=effective_dry_run)
            return {
                "mode": "single",
                "record": ElementFeedbackOut.model_validate(fb).model_dump(mode="json"),
            }
        batch: InsightsBatchResult = collect_due_insights(db, dry_run=effective_dry_run)
        return {"mode": "batch", **batch.model_dump(mode="json")}
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except (RuntimeError, httpx.HTTPError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Threads Insights 拉取失败：{sanitize_error_message(str(exc))}",
        ) from exc


@router.post("/feedbacks/skepticism", response_model=SkepticismReportResponse)
def report_skepticism(
    req: SkepticismReportRequest,
    db: Session = Depends(get_db),
) -> SkepticismReportResponse:
    """标记特定帖子的观众质疑记录（FB-3，累计 2 次触发审核台警示）。"""

    try:
        return record_audience_skepticism(db, req)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post(
    "/analytics/cases/{case_id}/review-conclusion",
    response_model=CaseReviewConclusionResponse,
)
def submit_review_conclusion(
    case_id: str,
    req: CaseReviewConclusionRequest,
    db: Session = Depends(get_db),
    current_user: AuthUser = Depends(require_auth),
) -> CaseReviewConclusionResponse:
    """FB-4：将双周复盘的人工结论（带日期与依据帖子）写回具体案例的 constraints 或 usage_scope。"""

    actor = resolve_actor_name(current_user, req.operator)
    sanitized_req = req.model_copy(update={"operator": actor})
    try:
        return writeback_review_conclusion(db, case_id, sanitized_req)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.get("/overview", response_model=OverviewDashboardResponse)
def get_overview_endpoint(
    trend_days: int = Query(default=7, ge=7, le=30),
    db: Session = Depends(get_db),
) -> OverviewDashboardResponse:
    """今日概览：待审数、今明排期、告警、账号健康墙、周日常/PR 比例、7/30天趋势及热门帖子。"""

    return get_overview_dashboard(db, trend_days=trend_days)


@router.get("/analytics/posts", response_model=PublishedPostsAnalyticsResponse)
def list_published_posts_analytics_endpoint(
    account_id: str | None = Query(default=None),
    post_type: str | None = Query(default=None),
    q: str | None = Query(default=None),
    sort_by: str = Query(default="views"),
    recent_window: int = Query(default=30, ge=5, le=200),
    min_samples: int = Query(default=5, ge=1, le=30),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
) -> PublishedPostsAnalyticsResponse:
    """PG-10 / DATA-3~DATA-6：已发布帖子列表，默认按浏览量降序，支持筛选与服务端分页。"""

    return get_published_posts_analytics(
        db,
        account_id=account_id,
        post_type=post_type,
        q=q,
        sort_by=sort_by,
        recent_window=recent_window,
        min_samples=min_samples,
        offset=offset,
        limit=limit,
    )


@router.post("/analytics/followers/record", response_model=DailyFollowerOut)
def record_daily_followers_endpoint(
    req: DailyFollowerRecordRequest,
    db: Session = Depends(get_db),
) -> DailyFollowerOut:
    """DATA-1：记录账号每日粉丝数快照并计算涨粉增量。"""

    effective_dry_run = resolve_effective_dry_run(req.dry_run, db=db)
    sanitized_req = req.model_copy(update={"dry_run": effective_dry_run})
    try:
        snap = record_daily_followers(db, sanitized_req)
        return DailyFollowerOut.model_validate(snap)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except (RuntimeError, httpx.HTTPError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"拉取粉丝数失败：{sanitize_error_message(str(exc))}",
        ) from exc


@router.get("/analytics/followers", response_model=list[DailyFollowerOut])
def list_daily_followers_endpoint(
    account_id: str | None = Query(default=None),
    limit: int = Query(default=60, ge=1, le=365),
    db: Session = Depends(get_db),
) -> list[DailyFollowerOut]:
    """DATA-1：查询每日粉丝数历史记录。"""

    return list_daily_followers(db, account_id=account_id, limit=limit)
