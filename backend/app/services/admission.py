from __future__ import annotations

import ipaddress
import re
import socket
from datetime import date
from urllib.parse import urlparse

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.case import CaseAdmissionAudit, CaseElement, ReferenceCase
from app.schemas.case import (
    CL1CheckItem,
    CL1CheckResult,
    CL2ManualAnswers,
    ReferenceCaseCandidateInput,
)

CASE_ID_PATTERN = re.compile(r"^TH-[A-Z]+-[0-9]{3}$")
VALID_HUMAN_GRADES = {"好", "中-好", "中", "差"}
THRESHOLD_GRADES = {"好", "中-好"}

VALID_FORMS = {
    "短故事",
    "对话体短故事",
    "短文 + 聊天截图",
    "短文+聊天截图",
    "截图（资料卡）",
    "截图(资料卡)",
    "一句话观点",
    "一句话比喻",
    "提问",
    "多段串文",
    "评分卡",
}
VALID_VALENCES = {"正向", "中性", "负向"}
VALID_USAGE_SCOPES = {"主体", "结构", "辅助", "互动"}
VALID_INSERTIONS = {"允许", "有条件", "禁止"}
VALID_ELEMENT_ROLES = {"Hook", "故事结构", "具体细节", "语言节奏", "视觉证据", "评论入口"}

INCOMPLETE_AI_NOTE_KEYWORDS = (
    "未读全评论",
    "未读全串文",
    "没读全评论",
    "没读全串文",
    "未看到评论",
    "未看到串文",
    "未展开评论",
    "未展开串文",
)

COMMENT_REF_KEYWORDS = ("评论区", "评论里", "评论中", "热评", "高赞评论")
THREAD_REF_KEYWORDS = ("串文", "后续帖", "2/2", "3/3")


def _normalize_grade(value: str | None) -> str | None:
    if value is None:
        return None
    return value.strip().replace("–", "-").replace("—", "-")


ALLOWED_LIVE_CHECK_HOSTS = {"threads.net", "www.threads.net", "threads.com", "www.threads.com"}


def _is_valid_http_url(url: str) -> bool:
    if not url or not url.strip():
        return False
    parsed = urlparse(url.strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _validate_safe_external_url(url: str) -> tuple[bool, str]:
    """SSRF guard: restrict live URL checks to allowed Threads domains and non-private resolved IPs."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False, "仅允许合法的 http/https 链接"
    host = parsed.hostname.lower().rstrip(".")
    if host not in ALLOWED_LIVE_CHECK_HOSTS:
        return False, f"安全策略阻断：仅允许检测 Threads 官方域名链接（当前域名：{host}）"
    try:
        addr_info = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except OSError:
        return False, f"域名解析失败：{host}"
    for entry in addr_info:
        ip_str = entry[4][0]
        try:
            ip_obj = ipaddress.ip_address(ip_str)
        except ValueError:
            return False, f"非法目标 IP：{ip_str}"
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        ):
            return False, "安全策略阻断：目标域名解析至受限内网或保留 IP"
    return True, "ok"


def _check_url_live(url: str, timeout: float) -> tuple[bool, str]:
    ok, reason = _validate_safe_external_url(url)
    if not ok:
        return False, reason
    try:
        with httpx.Client(timeout=timeout, follow_redirects=False) as client:
            resp = client.head(url)
            if resp.status_code == 405:
                resp = client.get(url)
            if resp.status_code < 400:
                return True, f"HTTP {resp.status_code} 可访问"
            return False, f"HTTP {resp.status_code} 不可访问"
    except httpx.HTTPError:
        return False, "外部链接探测失败或超时"


def run_cl1_checks(
    candidate: ReferenceCaseCandidateInput,
    *,
    db: Session | None = None,
    campaign_market: str | None = None,
    check_url_live: bool | None = None,
    allow_existing_case_id: bool = False,
) -> CL1CheckResult:
    """Execute PRD-v3 CL-1 ten deterministic machine checks."""

    target_market = campaign_market or settings.default_market
    do_live_url_check = settings.admission_check_url_live if check_url_live is None else check_url_live

    items: list[CL1CheckItem] = []
    warnings: list[str] = []

    # 1. 人工校验状态为已确认
    c1_pass = candidate.human_confirmation.strip() == "已确认"
    items.append(
        CL1CheckItem(
            code="CL1-01",
            name="人工校验状态",
            passed=c1_pass,
            detail="已确认" if c1_pass else f"当前状态为 '{candidate.human_confirmation}'，必须为 '已确认'",
        )
    )

    # 2. 五维人工档位齐全、属于受控枚举，且满足互动/痛点入库门槛（PRD §4.4）
    dim_map = {
        "interaction": candidate.assessment.interaction,
        "resonance": candidate.assessment.resonance,
        "hook": candidate.assessment.hook,
        "series": candidate.assessment.series,
        "adaptation": candidate.assessment.adaptation,
    }
    grade_errors: list[str] = []
    normalized_grades: dict[str, str | None] = {}
    for dim_name, dim_val in dim_map.items():
        g = _normalize_grade(dim_val.human)
        normalized_grades[dim_name] = g
        if not g or g not in VALID_HUMAN_GRADES:
            grade_errors.append(f"{dim_name}.human='{dim_val.human}' 非受控枚举 {sorted(VALID_HUMAN_GRADES)}")
    for threshold_dim in ("interaction", "resonance"):
        if normalized_grades[threshold_dim] in VALID_HUMAN_GRADES and normalized_grades[threshold_dim] not in THRESHOLD_GRADES:
            grade_errors.append(f"{threshold_dim}.human='{normalized_grades[threshold_dim]}' 未达到入库门槛（需为 好 或 中-好）")
    c2_pass = len(grade_errors) == 0
    items.append(
        CL1CheckItem(
            code="CL1-02",
            name="五维人工档位与入库门槛",
            passed=c2_pass,
            detail="五维人工档位齐全且通过门槛" if c2_pass else "; ".join(grade_errors),
        )
    )

    # 3. 原帖可访问
    if not _is_valid_http_url(candidate.url):
        c3_pass, c3_detail = False, f"URL 格式非法: '{candidate.url}'"
    elif do_live_url_check:
        c3_pass, c3_detail = _check_url_live(candidate.url, settings.admission_url_timeout_seconds)
    else:
        c3_pass, c3_detail = True, "URL 格式合法（离线模式跳过实时 HTTP 探测）"
    items.append(CL1CheckItem(code="CL1-03", name="原帖可访问", passed=c3_pass, detail=c3_detail))

    # 4. 作者、规范化链接、发布日期齐全，日期为可排序的 YYYY-MM-DD
    meta_errors: list[str] = []
    if not candidate.author.strip():
        meta_errors.append("缺少 author")
    if not candidate.url.strip():
        meta_errors.append("缺少 url")
    try:
        parsed_date = date.fromisoformat(candidate.post_date.strip())
        if parsed_date.isoformat() != candidate.post_date.strip():
            meta_errors.append(f"post_date 必须为标准 YYYY-MM-DD，当前为 '{candidate.post_date}'")
    except ValueError:
        meta_errors.append(f"post_date 非合法 YYYY-MM-DD 日期: '{candidate.post_date}'")
    c4_pass = len(meta_errors) == 0
    items.append(
        CL1CheckItem(
            code="CL1-04",
            name="作者/链接/日期齐全",
            passed=c4_pass,
            detail="元数据齐全且日期格式正确" if c4_pass else "; ".join(meta_errors),
        )
    )

    # 5. 原生市场与当前 Campaign 一致
    c5_pass = candidate.market.strip().upper() == target_market.strip().upper()
    items.append(
        CL1CheckItem(
            code="CL1-05",
            name="市场一致",
            passed=c5_pass,
            detail=f"market={candidate.market} 匹配目标市场 {target_market}"
            if c5_pass
            else f"market='{candidate.market}' 与目标市场 '{target_market}' 不一致",
        )
    )

    # 6. 已标形式与情绪方向且属于受控枚举
    tag_errors: list[str] = []
    if candidate.tags.form.strip() not in VALID_FORMS:
        tag_errors.append(f"form='{candidate.tags.form}' 不在受控枚举内")
    if candidate.tags.valence.strip() not in VALID_VALENCES:
        tag_errors.append(f"valence='{candidate.tags.valence}' 不在受控枚举内")
    c6_pass = len(tag_errors) == 0
    items.append(
        CL1CheckItem(
            code="CL1-06",
            name="形式与情绪方向标注",
            passed=c6_pass,
            detail=f"form={candidate.tags.form}, valence={candidate.tags.valence}" if c6_pass else "; ".join(tag_errors),
        )
    )

    # 7. 编号格式合法且全局唯一（永不重编号）
    id_errors: list[str] = []
    if not CASE_ID_PATTERN.match(candidate.case_id.strip()):
        id_errors.append(f"case_id='{candidate.case_id}' 不符合正则 ^TH-[A-Z]+-[0-9]{{3}}$")
    elif db is not None and not allow_existing_case_id:
        existing = db.scalar(select(ReferenceCase.case_id).where(ReferenceCase.case_id == candidate.case_id))
        if existing is not None:
            id_errors.append(f"case_id='{candidate.case_id}' 已存在于库中（禁止重编号或重复入库）")
    c7_pass = len(id_errors) == 0
    items.append(
        CL1CheckItem(
            code="CL1-07",
            name="编号唯一且格式合法",
            passed=c7_pass,
            detail=f"case_id={candidate.case_id} 校验通过" if c7_pass else "; ".join(id_errors),
        )
    )

    # 8. 无未解决的状态冲突（含 CL-7 用途范围与 CL-8 植入许可的逻辑一致性）
    conflict_errors: list[str] = []
    if candidate.has_unresolved_conflict:
        conflict_errors.append("存在未解决的状态冲突标记 (has_unresolved_conflict=true)")
    if candidate.usage_scope not in VALID_USAGE_SCOPES:
        conflict_errors.append(f"usage_scope='{candidate.usage_scope}' 不在受控枚举内")
    if candidate.insertion not in VALID_INSERTIONS:
        conflict_errors.append(f"insertion='{candidate.insertion}' 不在受控枚举内")
    if candidate.tags.valence == "负向":
        if candidate.insertion != "禁止":
            conflict_errors.append("CL-8 冲突：负向案例一律禁止植入 (insertion 必须为 '禁止')")
        if candidate.usage_scope == "主体":
            conflict_errors.append("CL-7 冲突：负向案例不可作为 '主体'，只能为 '结构'")
    if candidate.usage_scope == "主体" and normalized_grades["adaptation"] != "好":
        conflict_errors.append("CL-7 冲突：用途范围为 '主体' 时，改编空间人工档位必须为 '好'")
    c8_pass = len(conflict_errors) == 0
    items.append(
        CL1CheckItem(
            code="CL1-08",
            name="无未解决状态冲突",
            passed=c8_pass,
            detail="无状态与规则冲突" if c8_pass else "; ".join(conflict_errors),
        )
    )

    # 9. AI 解释未自述未读全评论或串文
    ai_notes = {name: (dim.ai_note or "") for name, dim in dim_map.items()}
    incomplete_hits: list[str] = []
    for dim_name, note in ai_notes.items():
        for kw in INCOMPLETE_AI_NOTE_KEYWORDS:
            if kw in note:
                incomplete_hits.append(f"{dim_name}.ai_note 含 '{kw}'")
    c9_pass = len(incomplete_hits) == 0
    items.append(
        CL1CheckItem(
            code="CL1-09",
            name="AI 解释无未读全声明",
            passed=c9_pass,
            detail="AI 解释完整" if c9_pass else "; ".join(incomplete_hits),
        )
    )

    # 10. AI 解释及拆解元素引用的串文、截图、评论都能在存档里找到（含 CL-10, CL-11）
    evidence_errors: list[str] = []
    if not candidate.source.first_post.strip():
        evidence_errors.append("source.first_post 存档为空")
    has_comments = len([c for c in candidate.source.visible_comments if c.strip()]) > 0
    has_thread = len([t for t in candidate.source.author_thread if t.strip()]) > 0

    for dim_name, note in ai_notes.items():
        if any(kw in note for kw in COMMENT_REF_KEYWORDS) and not has_comments:
            evidence_errors.append(f"{dim_name}.ai_note 引用了评论内容，但 source.visible_comments 为空")
        if any(kw in note for kw in THREAD_REF_KEYWORDS) and not has_thread:
            evidence_errors.append(f"{dim_name}.ai_note 引用了串文内容，但 source.author_thread 为空")

    for elem in candidate.elements:
        if elem.role not in VALID_ELEMENT_ROLES:
            evidence_errors.append(f"元素 {elem.element_id} 的 role='{elem.role}' 不在受控枚举内")
        if not elem.evidence.strip():
            evidence_errors.append(f"元素 {elem.element_id} 缺少 evidence 出处（违反 CL-10）")
        if elem.role == "评论入口":
            is_direct_question = candidate.tags.form == "提问" or ("?" in candidate.source.first_post)
            if not has_comments and not is_direct_question:
                evidence_errors.append(
                    f"元素 {elem.element_id} 为评论入口，但既无存档评论、首帖也不是提问句（违反 CL-11）"
                )
        if ("评论" in elem.evidence) and not has_comments:
            evidence_errors.append(f"元素 {elem.element_id} evidence 指向评论，但存档无评论")
        if ("串文" in elem.evidence) and not has_thread:
            evidence_errors.append(f"元素 {elem.element_id} evidence 指向串文，但存档无串文")

    c10_pass = len(evidence_errors) == 0
    items.append(
        CL1CheckItem(
            code="CL1-10",
            name="分析与元素证据可复核",
            passed=c10_pass,
            detail="所有分析与元素均有存档支撑" if c10_pass else "; ".join(evidence_errors),
        )
    )

    if candidate.source.evidence_level == "仅首帖":
        warnings.append("证据等级为「仅首帖」：审核台将自动标注「证据：仅首帖」（CL-12）")
    if normalized_grades["hook"] in {"中", "差"}:
        warnings.append("人工 Hook 档位为中及以下：生成阶段不得从本条借 Hook（PRD §4.4）")

    failed_codes = [item.code for item in items if not item.passed]
    return CL1CheckResult(
        case_id=candidate.case_id,
        passed=len(failed_codes) == 0,
        failed_codes=failed_codes,
        items=items,
        warnings=warnings,
    )


def cl2_all_passed(answers: CL2ManualAnswers) -> bool:
    return (
        answers.can_understand_original
        and answers.analysis_grounded_in_archive
        and answers.passes_safety_exclusions
        and answers.no_brand_safety_risk
    )


def _persist_case_and_elements(
    db: Session,
    candidate: ReferenceCaseCandidateInput,
    status: str,
) -> ReferenceCase:
    tid = db.info.get("tenant_id")
    wid = db.info.get("workspace_id")
    code = candidate.case_id.strip()
    case_obj = ReferenceCase(
        case_id=code,
        code=code,
        tenant_id=tid,
        workspace_id=wid,
        title_zh=candidate.title_zh.strip(),
        url=candidate.url.strip(),
        author=candidate.author.strip(),
        post_date=date.fromisoformat(candidate.post_date.strip()),
        market=candidate.market.strip().upper(),
        language=candidate.language.strip(),
        human_confirmation=candidate.human_confirmation.strip(),
        status=status,
        source=candidate.source.model_dump(),
        assessment=candidate.assessment.model_dump(),
        form=candidate.tags.form.strip(),
        valence=candidate.tags.valence.strip(),
        legacy_archetype=candidate.legacy_archetype,
        usage_scope=candidate.usage_scope.strip(),
        carrier=candidate.carrier.strip(),
        insertion=candidate.insertion.strip(),
        insertion_note=candidate.insertion_note,
        constraints=list(candidate.constraints),
        has_unresolved_conflict=candidate.has_unresolved_conflict,
        usage_count=0,
    )
    db.add(case_obj)

    for elem in candidate.elements:
        db.add(
            CaseElement(
                element_id=elem.element_id.strip(),
                case_id=case_obj.case_id,
                tenant_id=tid,
                workspace_id=wid,
                role=elem.role.strip(),
                mechanism=elem.mechanism.strip(),
                pattern=elem.pattern.strip(),
                evidence=elem.evidence.strip(),
            )
        )
    return case_obj


def admit_case(
    db: Session,
    candidate: ReferenceCaseCandidateInput,
    cl2_answers: CL2ManualAnswers,
    *,
    operator: str = "reviewer",
    campaign_market: str | None = None,
    check_url_live: bool | None = None,
) -> tuple[ReferenceCase | None, CL1CheckResult, CaseAdmissionAudit]:
    """Run CL-1 + CL-2 admission flow and record audit trail."""

    cl1_result = run_cl1_checks(
        candidate,
        db=db,
        campaign_market=campaign_market,
        check_url_live=check_url_live,
    )

    if not cl1_result.passed:
        audit = CaseAdmissionAudit(
            case_id=candidate.case_id,
            action="REJECT",
            cl1_passed=False,
            cl1_results=[item.model_dump() for item in cl1_result.items],
            cl2_answers=cl2_answers.model_dump(),
            operator=operator,
        )
        db.add(audit)
        db.commit()
        db.refresh(audit)
        return None, cl1_result, audit

    if cl2_all_passed(cl2_answers):
        case_obj = _persist_case_and_elements(db, candidate, status="ADMITTED")
        audit = CaseAdmissionAudit(
            case_id=candidate.case_id,
            action="ADMIT",
            cl1_passed=True,
            cl1_results=[item.model_dump() for item in cl1_result.items],
            cl2_answers=cl2_answers.model_dump(),
            operator=operator,
        )
        db.add(audit)
        db.commit()
        db.refresh(case_obj)
        db.refresh(audit)
        return case_obj, cl1_result, audit

    # CL-2 未全过：根据 route_to_negative_library 决定入负例库（CL-4）还是拒绝
    if cl2_answers.route_to_negative_library:
        case_obj = _persist_case_and_elements(db, candidate, status="NEGATIVE")
        audit = CaseAdmissionAudit(
            case_id=candidate.case_id,
            action="NEGATIVE",
            cl1_passed=True,
            cl1_results=[item.model_dump() for item in cl1_result.items],
            cl2_answers=cl2_answers.model_dump(),
            operator=operator,
        )
        db.add(audit)
        db.commit()
        db.refresh(case_obj)
        db.refresh(audit)
        return case_obj, cl1_result, audit

    audit = CaseAdmissionAudit(
        case_id=candidate.case_id,
        action="REJECT",
        cl1_passed=True,
        cl1_results=[item.model_dump() for item in cl1_result.items],
        cl2_answers=cl2_answers.model_dump(),
        operator=operator,
    )
    db.add(audit)
    db.commit()
    db.refresh(audit)
    return None, cl1_result, audit


def override_admit_case(
    db: Session,
    candidate: ReferenceCaseCandidateInput,
    cl2_answers: CL2ManualAnswers,
    *,
    override_reason: str,
    operator: str = "reviewer",
    campaign_market: str | None = None,
    check_url_live: bool | None = None,
) -> tuple[ReferenceCase, CL1CheckResult, CaseAdmissionAudit]:
    """CL-3: Manual override admission when CL-1 has false positives; always logged to audit table."""

    if not cl2_all_passed(cl2_answers):
        raise ValueError("CL-3 特批放行仅适用于 CL-1 机检误判，CL-2 人工复读四问必须全部为『是』")

    # 仍然禁止重复 case_id（永不重编号硬约束）
    existing = db.scalar(select(ReferenceCase.case_id).where(ReferenceCase.case_id == candidate.case_id))
    if existing is not None:
        raise ValueError(f"case_id='{candidate.case_id}' 已存在，不允许特批覆盖")

    cl1_result = run_cl1_checks(
        candidate,
        db=db,
        campaign_market=campaign_market,
        check_url_live=check_url_live,
    )

    case_obj = _persist_case_and_elements(db, candidate, status="ADMITTED")
    audit = CaseAdmissionAudit(
        case_id=candidate.case_id,
        action="OVERRIDE",
        cl1_passed=cl1_result.passed,
        cl1_results=[item.model_dump() for item in cl1_result.items],
        cl2_answers=cl2_answers.model_dump(),
        override_failed_items=cl1_result.failed_codes,
        override_reason=override_reason.strip(),
        operator=operator,
    )
    db.add(audit)
    db.commit()
    db.refresh(case_obj)
    db.refresh(audit)
    return case_obj, cl1_result, audit
