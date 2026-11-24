from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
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
from app.services.analytics import (
    collect_due_insights,
    collect_insights_for_task,
    get_element_analytics_board,
    record_audience_skepticism,
    writeback_review_conclusion,
)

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

    try:
        if req.publish_task_id:
            age = req.post_age_days or 1
            fb = collect_insights_for_task(db, req.publish_task_id, age, dry_run=req.dry_run)
            return {
                "mode": "single",
                "record": ElementFeedbackOut.model_validate(fb).model_dump(mode="json"),
            }
        batch: InsightsBatchResult = collect_due_insights(db, dry_run=req.dry_run)
        return {"mode": "batch", **batch.model_dump(mode="json")}
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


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
) -> CaseReviewConclusionResponse:
    """FB-4：将双周复盘的人工结论（带日期与依据帖子）写回具体案例的 constraints 或 usage_scope。"""

    try:
        return writeback_review_conclusion(db, case_id, req)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
