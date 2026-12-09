import logging
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.core.database import get_db
from app.core.security import AuthUser, rate_limit, require_permissions, resolve_actor_name
from app.core.tenancy import DEFAULT_TENANT_ID

logger = logging.getLogger(__name__)
from app.models.account import Account
from app.models.candidate import Candidate
from app.models.case import CaseAdmissionAudit, CaseElement, CaseUsageLog, InsertionLanguageSample, ReferenceCase
from app.models.publish import PublishTask
from app.schemas.case import (
    CL1CheckResult,
    CaseAdmissionAuditOut,
    CaseOverrideRequest,
    CaseSubmitRequest,
    ReferenceCaseCandidateInput,
    ReferenceCaseOut,
)
from app.services.admission import admit_case, override_admit_case, run_cl1_checks
from app.services.case_importer import import_cases_from_file
from app.services.google_sheet_sync import (
    get_case_sheet_sync_config,
    save_case_sheet_sync_config,
    sync_cases_from_google_sheet,
)

router = APIRouter(prefix="/cases", tags=["cases"])


@router.post("/check", response_model=CL1CheckResult)
def check_case_cl1(
    payload: ReferenceCaseCandidateInput,
    campaign_market: str | None = Query(default=None),
    check_url_live: bool | None = Query(default=None),
    db: Session = Depends(get_db),
) -> CL1CheckResult:
    """执行 CL-1 十项确定性机检。"""

    return run_cl1_checks(
        payload,
        db=db,
        campaign_market=campaign_market,
        check_url_live=check_url_live,
    )


@router.post("", status_code=status.HTTP_201_CREATED)
def submit_case(
    req: CaseSubmitRequest,
    db: Session = Depends(get_db),
    current_user: AuthUser = require_permissions("case:admit"),
) -> dict:
    """提交并复核新案例入库（仅管理员可复核准入：CL-1 机检 + CL-2 人工复读四问）。"""

    case_obj, cl1_result, audit = admit_case(
        db,
        req.case,
        req.cl2_answers,
        operator=resolve_actor_name(current_user, req.operator),
        campaign_market=req.campaign_market,
        check_url_live=req.check_url_live,
    )
    if case_obj is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": "案例未通过准入检查",
                "cl1_result": cl1_result.model_dump(),
                "audit_id": audit.id,
            },
        )

    case_loaded = db.scalar(
        select(ReferenceCase)
        .options(selectinload(ReferenceCase.elements))
        .where(ReferenceCase.case_id == case_obj.case_id)
    )
    return {
        "case": ReferenceCaseOut.model_validate(case_loaded).model_dump(mode="json"),
        "cl1_result": cl1_result.model_dump(),
        "audit": CaseAdmissionAuditOut.model_validate(audit).model_dump(mode="json"),
    }


@router.get("", response_model=list[ReferenceCaseOut])
def list_cases(
    response: Response,
    usage_scope: str | None = Query(default=None),
    form: str | None = Query(default=None),
    valence: str | None = Query(default=None),
    insertion: str | None = Query(default=None),
    case_status: str | None = Query(default="ADMITTED", alias="status"),
    q: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[ReferenceCase]:
    """案例检索列表（支持按 usage_scope, form, valence, insertion, status, q 筛选与分页）。"""

    filters = []
    if case_status:
        filters.append(ReferenceCase.status == case_status)
    if usage_scope:
        filters.append(ReferenceCase.usage_scope == usage_scope)
    if form:
        filters.append(ReferenceCase.form == form)
    if valence:
        filters.append(ReferenceCase.valence == valence)
    if insertion:
        filters.append(ReferenceCase.insertion == insertion)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        filters.append(
            or_(
                ReferenceCase.case_id.ilike(pattern),
                ReferenceCase.title_zh.ilike(pattern),
                ReferenceCase.author.ilike(pattern),
            )
        )

    total = db.scalar(select(func.count(ReferenceCase.case_id)).where(*filters)) or 0
    response.headers["X-Total-Count"] = str(total)

    stmt = (
        select(ReferenceCase)
        .options(selectinload(ReferenceCase.elements))
        .where(*filters)
        .order_by(ReferenceCase.case_id.asc())
        .offset(offset)
        .limit(limit)
    )
    return list(db.scalars(stmt).all())


@router.get("/insertion-samples")
def list_insertion_samples(db: Session = Depends(get_db)) -> list[dict]:
    """查询 INSERTION LANGUAGE LIBRARY 全部植入语言样本（区分真实竞品样本与团队模板）。"""

    rows = list(
        db.scalars(
            select(InsertionLanguageSample).order_by(InsertionLanguageSample.sample_id.asc())
        ).all()
    )
    return [
        {
            "sample_id": r.sample_id,
            "brand_source": r.brand_source,
            "is_team_template": r.is_team_template,
            "excerpt": r.excerpt,
            "mention_pattern": r.mention_pattern,
            "mention_position": r.mention_position,
            "tone": r.tone,
            "reusable_rule": r.reusable_rule,
            "avoid": r.avoid,
            "use_count": r.use_count,
        }
        for r in rows
    ]


class CaseArchiveRequest(BaseModel):
    reason: str = Field(..., min_length=2, max_length=300, description="归档/淘汰原因（如重复消耗、热点失效、高打回/质疑）")
    replacement_case_id: str | None = Field(default=None, max_length=64)
    operator: str = Field(default="operator", min_length=1, max_length=64)


@router.get("/maintenance/summary")
def get_case_maintenance_summary(db: Session = Depends(get_db)) -> dict:
    """案例库容量监控（100条活跃上限）与待淘汰案例建议列表。"""

    all_cases = list(
        db.scalars(
            select(ReferenceCase).options(selectinload(ReferenceCase.elements)).order_by(ReferenceCase.case_id.asc())
        ).all()
    )
    active_cases = [c for c in all_cases if c.status == "ADMITTED"]
    archived_cases = [c for c in all_cases if c.status == "ARCHIVED"]
    max_uses = int(settings.max_case_usage_count)
    capacity_limit = int(settings.active_case_capacity_limit)

    retirement_candidates: list[dict] = []
    for c in active_cases:
        reasons: list[str] = []
        if int(c.usage_count or 0) >= max_uses:
            reasons.append(f"已达使用次数上限 ({c.usage_count}/{max_uses})")
        total_rejects = sum(int(e.reject_count or 0) for e in (c.elements or []))
        total_skeptics = sum(int(e.skeptic_count or 0) for e in (c.elements or []))
        if total_rejects >= 3:
            reasons.append(f"关联元素累计被打回 {total_rejects} 次")
        if total_skeptics >= 2:
            reasons.append(f"关联元素累计触发观众质疑 {total_skeptics} 次")

        if reasons:
            retirement_candidates.append(
                {
                    "case_id": c.case_id,
                    "title_zh": c.title_zh,
                    "usage_count": int(c.usage_count or 0),
                    "total_rejects": total_rejects,
                    "total_skeptics": total_skeptics,
                    "reasons": reasons,
                }
            )

    return {
        "active_count": len(active_cases),
        "archived_count": len(archived_cases),
        "capacity_limit": capacity_limit,
        "over_capacity": len(active_cases) > capacity_limit,
        "max_case_usage_count": max_uses,
        "retirement_candidates_count": len(retirement_candidates),
        "retirement_candidates": retirement_candidates,
    }


@router.post("/{case_id}/archive")
def archive_case(
    case_id: str,
    req: CaseArchiveRequest,
    db: Session = Depends(get_db),
    current_user: AuthUser = require_permissions("case:archive"),
) -> dict:
    """将案例从活跃库淘汰归档（保留原文、永久 ID 与人工反馈，不再参与生成检索）。"""

    case_obj = db.get(ReferenceCase, case_id)
    if case_obj is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Case '{case_id}' not found")
    if case_obj.tenant_id is None and current_user.tenant_id != DEFAULT_TENANT_ID:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="平台公共精选案例仅支持只读引用，禁止租户归档")
    if case_obj.status == "ARCHIVED":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"案例 {case_id} 已经处于已归档状态")

    now = datetime.now(timezone.utc)
    case_obj.status = "ARCHIVED"
    assessment = dict(case_obj.assessment or {})
    assessment["archive_reason"] = req.reason.strip()
    assessment["archived_at"] = now.isoformat()
    if req.replacement_case_id:
        assessment["replacement_case_id"] = req.replacement_case_id.strip()
    case_obj.assessment = assessment

    audit = CaseAdmissionAudit(
        case_id=case_obj.case_id,
        action="ARCHIVE",
        cl1_passed=True,
        cl1_results=[],
        cl2_answers={"replacement_case_id": req.replacement_case_id},
        override_reason=req.reason.strip(),
        operator=resolve_actor_name(current_user, req.operator),
    )
    db.add(audit)
    db.commit()
    db.refresh(case_obj)

    active_count = db.scalar(select(func.count(ReferenceCase.case_id)).where(ReferenceCase.status == "ADMITTED")) or 0
    return {
        "case_id": case_obj.case_id,
        "status": case_obj.status,
        "archive_reason": req.reason.strip(),
        "replacement_case_id": req.replacement_case_id,
        "active_count": int(active_count),
    }


@router.post("/{case_id}/restore")
def restore_archived_case(
    case_id: str,
    operator: str = Query(default="operator"),
    db: Session = Depends(get_db),
    current_user: AuthUser = require_permissions("case:archive"),
) -> dict:
    """将已归档案例恢复为活跃状态（ADMITTED），占用一个活跃名额。"""

    case_obj = db.get(ReferenceCase, case_id)
    if case_obj is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Case '{case_id}' not found")
    if case_obj.tenant_id is None and current_user.tenant_id != DEFAULT_TENANT_ID:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="平台公共精选案例禁止租户修改状态")
    case_obj.status = "ADMITTED"
    db.add(
        CaseAdmissionAudit(
            case_id=case_obj.case_id,
            action="RESTORE",
            cl1_passed=True,
            cl1_results=[],
            override_reason="人工恢复归档案例",
            operator=resolve_actor_name(current_user, operator),
        )
    )
    db.commit()
    active_count = db.scalar(select(func.count(ReferenceCase.case_id)).where(ReferenceCase.status == "ADMITTED")) or 0
    return {
        "case_id": case_obj.case_id,
        "status": case_obj.status,
        "active_count": int(active_count),
        "over_capacity": int(active_count) > int(settings.active_case_capacity_limit),
    }


class CaseElementPatch(BaseModel):
    element_id: str = Field(..., min_length=1, max_length=64)
    role: str = Field(..., min_length=1, max_length=32)
    mechanism: str = Field(..., min_length=1)
    pattern: str = Field(..., min_length=1)
    evidence: str = Field(default="首帖全文")


class CaseUpdateRequest(BaseModel):
    title_zh: str | None = None
    human_confirmation: str | None = None
    usage_scope: str | None = None
    form: str | None = None
    valence: str | None = None
    carrier: str | None = None
    insertion: str | None = None
    insertion_note: str | None = None
    constraints: list[str] | None = None
    first_post: str | None = None
    elements: list[CaseElementPatch] | None = None
    operator: str = "web-console"


class CaseBatchImportRequest(BaseModel):
    filename: str = Field(..., min_length=3, max_length=255)
    content_base64: str = Field(..., min_length=4, max_length=10_500_000)
    operator: str = Field(default="web-console", max_length=64)


@router.post("/import", dependencies=[rate_limit("cases_import", max_requests=20, window_seconds=60)])
def batch_import_cases(
    req: CaseBatchImportRequest,
    db: Session = Depends(get_db),
    current_user: AuthUser = require_permissions("case:import"),
) -> dict:
    """支持网页端上传 .xlsx / .csv / .json 批量新增或增量更新案例库（保留已有使用计数与归因）。"""
    try:
        return import_cases_from_file(
            db,
            filename=req.filename,
            content_base64=req.content_base64,
            operator=resolve_actor_name(current_user, req.operator),
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Batch case import failed for file '%s'", req.filename)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="文件解析或导入失败，请检查文件格式与编码后重试",
        ) from exc


class CaseGoogleSheetConfigRequest(BaseModel):
    sheet_url: str = Field(default="", max_length=500)
    auto_sync_enabled: bool = False
    sync_interval_minutes: int = Field(default=360, ge=30, le=1440)


class CaseGoogleSheetSyncRequest(BaseModel):
    sheet_url: str | None = Field(default=None, max_length=500)
    operator: str = Field(default="web-console", max_length=64)


@router.get("/google-sheet/config")
def get_google_sheet_sync_config_endpoint(
    db: Session = Depends(get_db),
    current_user: AuthUser = require_permissions("case:read"),
) -> dict:
    """查看当前工作区案例库 Google Sheet 同步配置与最近同步状态。"""
    return get_case_sheet_sync_config(db, current_user.workspace_id)


@router.put("/google-sheet/config")
def update_google_sheet_sync_config_endpoint(
    req: CaseGoogleSheetConfigRequest,
    db: Session = Depends(get_db),
    current_user: AuthUser = require_permissions("case:import"),
) -> dict:
    """配置案例库 Google Sheet 主库地址与定时只读同步策略（仅管理员可操作）。"""
    try:
        return save_case_sheet_sync_config(
            db,
            workspace_id=current_user.workspace_id,
            sheet_url=req.sheet_url,
            auto_sync_enabled=req.auto_sync_enabled,
            sync_interval_minutes=req.sync_interval_minutes,
            updated_by=resolve_actor_name(current_user, "admin"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post("/google-sheet/sync", dependencies=[rate_limit("cases_gsheet_sync", max_requests=10, window_seconds=60)])
def trigger_google_sheet_sync_endpoint(
    req: CaseGoogleSheetSyncRequest | None = None,
    db: Session = Depends(get_db),
    current_user: AuthUser = require_permissions("case:import"),
) -> dict:
    """立即从 Google Sheet 主库执行一次单向只读增量同步（保留本地使用次数与历史引用记录，仅管理员可操作）。"""
    try:
        return sync_cases_from_google_sheet(
            db,
            workspace_id=current_user.workspace_id,
            sheet_url=(req.sheet_url if req else None),
            operator=resolve_actor_name(current_user, req.operator if req else "web-console"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.get("/{case_id}", response_model=ReferenceCaseOut)
def get_case(case_id: str, db: Session = Depends(get_db)) -> ReferenceCase:
    case_obj = db.scalar(
        select(ReferenceCase)
        .options(selectinload(ReferenceCase.elements))
        .where(ReferenceCase.case_id == case_id)
    )
    if case_obj is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Case '{case_id}' not found")
    return case_obj


@router.patch("/{case_id}", response_model=ReferenceCaseOut)
def update_case(
    case_id: str,
    req: CaseUpdateRequest,
    db: Session = Depends(get_db),
    current_user: AuthUser = require_permissions("case:write"),
) -> ReferenceCase:
    """在线编辑已入库案例的元数据、原帖存档、约束与元素拆解（保留历史使用计数与审计留痕）。"""
    case_obj = db.scalar(
        select(ReferenceCase)
        .options(selectinload(ReferenceCase.elements))
        .where(ReferenceCase.case_id == case_id)
    )
    if case_obj is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Case '{case_id}' not found")
    if case_obj.tenant_id is None and current_user.tenant_id != DEFAULT_TENANT_ID:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="平台公共精选案例为只读，无法由租户直接修改")

    if req.title_zh is not None:
        case_obj.title_zh = req.title_zh.strip()
    if req.human_confirmation is not None:
        case_obj.human_confirmation = req.human_confirmation.strip()
    if req.usage_scope is not None:
        case_obj.usage_scope = req.usage_scope.strip()
    if req.form is not None:
        case_obj.form = req.form.strip()
    if req.valence is not None:
        case_obj.valence = req.valence.strip()
    if req.carrier is not None:
        case_obj.carrier = req.carrier.strip()
    if req.insertion is not None:
        case_obj.insertion = req.insertion.strip()
    if req.insertion_note is not None:
        case_obj.insertion_note = req.insertion_note.strip()
    if req.constraints is not None:
        case_obj.constraints = [c.strip() for c in req.constraints if c and c.strip()]
    if req.first_post is not None:
        src = dict(case_obj.source or {})
        src["first_post"] = req.first_post.strip()
        case_obj.source = src

    if req.elements is not None:
        existing_map = {e.element_id: e for e in case_obj.elements}
        for el in req.elements:
            eid = el.element_id.strip()
            if eid in existing_map:
                target = existing_map[eid]
                target.role = el.role.strip()
                target.mechanism = el.mechanism.strip()
                target.pattern = el.pattern.strip()
                target.evidence = el.evidence.strip() or "首帖全文"
            else:
                db.add(
                    CaseElement(
                        element_id=eid,
                        case_id=case_obj.case_id,
                        role=el.role.strip(),
                        mechanism=el.mechanism.strip(),
                        pattern=el.pattern.strip(),
                        evidence=el.evidence.strip() or "首帖全文",
                    )
                )

    db.add(
        CaseAdmissionAudit(
            case_id=case_obj.case_id,
            action="UPDATE",
            cl1_passed=True,
            cl1_results=[],
            override_reason="人工在线编辑案例配置",
            operator=resolve_actor_name(current_user, req.operator),
        )
    )
    db.commit()
    refreshed = db.scalar(
        select(ReferenceCase)
        .options(selectinload(ReferenceCase.elements))
        .where(ReferenceCase.case_id == case_id)
    )
    assert refreshed is not None
    return refreshed


@router.post("/{case_id}/override", status_code=status.HTTP_201_CREATED)
def override_case(
    case_id: str,
    req: CaseOverrideRequest,
    db: Session = Depends(get_db),
    current_user: AuthUser = require_permissions("case:override"),
) -> dict:
    """CL-3 带有理由的人工特批放行接口（仅管理员可复核特批）。"""

    if req.case.case_id != case_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"路径参数 case_id='{case_id}' 与请求体 case_id='{req.case.case_id}' 不一致",
        )
    try:
        case_obj, cl1_result, audit = override_admit_case(
            db,
            req.case,
            req.cl2_answers,
            override_reason=req.override_reason,
            operator=resolve_actor_name(current_user, req.operator),
            campaign_market=req.campaign_market,
            check_url_live=req.check_url_live,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    case_loaded = db.scalar(
        select(ReferenceCase)
        .options(selectinload(ReferenceCase.elements))
        .where(ReferenceCase.case_id == case_obj.case_id)
    )
    return {
        "case": ReferenceCaseOut.model_validate(case_loaded).model_dump(mode="json"),
        "cl1_result": cl1_result.model_dump(),
        "audit": CaseAdmissionAuditOut.model_validate(audit).model_dump(mode="json"),
    }


@router.get("/{case_id}/usages")
def list_case_usages(case_id: str, db: Session = Depends(get_db)) -> dict:
    """P0-3: 查询某案例被哪些账号、在什么时间、用于哪条帖子引用（兼容老数据兜底回溯）。"""
    case_obj = db.get(ReferenceCase, case_id)
    if case_obj is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Case '{case_id}' not found")

    logs = list(
        db.scalars(
            select(CaseUsageLog)
            .where(CaseUsageLog.case_id == case_id)
            .order_by(CaseUsageLog.used_at.desc())
        ).all()
    )

    usages: list[dict] = []
    seen_task_ids: set[str] = set()

    for log in logs:
        acc = db.get(Account, log.account_id) if log.account_id else None
        task = db.get(PublishTask, log.publish_task_id) if log.publish_task_id else None
        if log.publish_task_id:
            seen_task_ids.add(log.publish_task_id)
        usages.append(
            {
                "id": log.id,
                "used_at": log.used_at.isoformat() if log.used_at else None,
                "account_id": log.account_id,
                "account_handle": acc.handle if acc else "-",
                "account_display_name": acc.display_name if acc else "-",
                "candidate_id": log.candidate_id,
                "publish_task_id": log.publish_task_id,
                "post_type": log.post_type,
                "status": task.status if task else "PUBLISHED",
                "threads_post_id": log.threads_post_id or (task.threads_post_id if task else None),
                "body_preview": log.body_preview,
            }
        )

    # Historical fallback: if pre-migration usages exist without CaseUsageLog rows, scan Candidates & PublishTasks
    if not usages and (case_obj.usage_count or 0) > 0:
        all_cands = list(db.scalars(select(Candidate).order_by(Candidate.created_at.desc())).all())
        for cand in all_cands:
            refs = list(cand.references_data or [])
            if not any(r.get("case_id") == case_id for r in refs):
                continue
            tasks = list(
                db.scalars(
                    select(PublishTask)
                    .where(PublishTask.candidate_id == cand.id, PublishTask.status.in_(["PUBLISHED", "SCHEDULED"]))
                    .order_by(PublishTask.scheduled_at.desc())
                ).all()
            )
            for t in tasks:
                if t.id in seen_task_ids:
                    continue
                seen_task_ids.add(t.id)
                acc = db.get(Account, t.account_id or cand.account_id) if (t.account_id or cand.account_id) else None
                used_dt = t.published_at or t.scheduled_at or cand.created_at
                usages.append(
                    {
                        "id": f"fallback-{t.id}",
                        "used_at": used_dt.isoformat() if used_dt else None,
                        "account_id": acc.id if acc else None,
                        "account_handle": acc.handle if acc else "-",
                        "account_display_name": acc.display_name if acc else "-",
                        "candidate_id": cand.id,
                        "publish_task_id": t.id,
                        "post_type": cand.post_type or "日常贴",
                        "status": t.status,
                        "threads_post_id": t.threads_post_id,
                        "body_preview": (cand.body or "")[:200],
                    }
                )

    return {
        "case_id": case_obj.case_id,
        "title_zh": case_obj.title_zh,
        "usage_count": int(case_obj.usage_count or 0),
        "usages": usages,
    }


@router.get("/{case_id}/audits", response_model=list[CaseAdmissionAuditOut])
def list_case_audits(case_id: str, db: Session = Depends(get_db)) -> list[CaseAdmissionAudit]:
    stmt = (
        select(CaseAdmissionAudit)
        .where(CaseAdmissionAudit.case_id == case_id)
        .order_by(CaseAdmissionAudit.created_at.desc())
    )
    return list(db.scalars(stmt).all())
