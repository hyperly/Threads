from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.database import get_db
from app.models.case import CaseAdmissionAudit, ReferenceCase
from app.schemas.case import (
    CL1CheckResult,
    CaseAdmissionAuditOut,
    CaseOverrideRequest,
    CaseSubmitRequest,
    ReferenceCaseCandidateInput,
    ReferenceCaseOut,
)
from app.services.admission import admit_case, override_admit_case, run_cl1_checks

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
) -> dict:
    """提交新案例（执行 CL-1 机检 + CL-2 人工复读四问，支持 CL-4 负例库分流）。"""

    case_obj, cl1_result, audit = admit_case(
        db,
        req.case,
        req.cl2_answers,
        operator=req.operator,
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
    usage_scope: str | None = Query(default=None),
    form: str | None = Query(default=None),
    valence: str | None = Query(default=None),
    insertion: str | None = Query(default=None),
    case_status: str | None = Query(default="ADMITTED", alias="status"),
    db: Session = Depends(get_db),
) -> list[ReferenceCase]:
    """案例检索列表（支持按 usage_scope, form, valence, insertion, status 筛选）。"""

    stmt = select(ReferenceCase).options(selectinload(ReferenceCase.elements))
    if case_status:
        stmt = stmt.where(ReferenceCase.status == case_status)
    if usage_scope:
        stmt = stmt.where(ReferenceCase.usage_scope == usage_scope)
    if form:
        stmt = stmt.where(ReferenceCase.form == form)
    if valence:
        stmt = stmt.where(ReferenceCase.valence == valence)
    if insertion:
        stmt = stmt.where(ReferenceCase.insertion == insertion)
    stmt = stmt.order_by(ReferenceCase.case_id.asc())
    return list(db.scalars(stmt).all())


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


@router.post("/{case_id}/override", status_code=status.HTTP_201_CREATED)
def override_case(
    case_id: str,
    req: CaseOverrideRequest,
    db: Session = Depends(get_db),
) -> dict:
    """CL-3 带有理由的人工特批放行接口。"""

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
            operator=req.operator,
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


@router.get("/{case_id}/audits", response_model=list[CaseAdmissionAuditOut])
def list_case_audits(case_id: str, db: Session = Depends(get_db)) -> list[CaseAdmissionAudit]:
    stmt = (
        select(CaseAdmissionAudit)
        .where(CaseAdmissionAudit.case_id == case_id)
        .order_by(CaseAdmissionAudit.created_at.desc())
    )
    return list(db.scalars(stmt).all())
