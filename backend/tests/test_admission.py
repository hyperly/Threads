from copy import deepcopy

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.case import CaseAdmissionAudit, ReferenceCase
from app.schemas.case import CL2ManualAnswers, ReferenceCaseCandidateInput
from app.services.admission import admit_case, override_admit_case, run_cl1_checks


def _base_case_dict() -> dict:
    return {
        "case_id": "TH-DATING-101",
        "title_zh": "测试正向短故事",
        "url": "https://www.threads.net/@tester/post/101",
        "author": "@tester",
        "post_date": "2026-10-01",
        "market": "US",
        "language": "en",
        "human_confirmation": "已确认",
        "source": {
            "first_post": "Met someone who actually brought an extra umbrella on our first walk.",
            "author_thread": [],
            "visible_comments": [],
            "coverage_note": "仅首帖",
            "evidence_level": "仅首帖",
        },
        "assessment": {
            "interaction": {"ai": "好", "ai_note": "互动高", "human": "好", "human_note": ""},
            "resonance": {"ai": "好", "ai_note": "共鸣强", "human": "好", "human_note": ""},
            "hook": {"ai": "好", "ai_note": "开头直接", "human": "好", "human_note": ""},
            "series": {"ai": "中-好", "ai_note": "可做系列", "human": "中-好", "human_note": ""},
            "adaptation": {"ai": "好", "ai_note": "可改编", "human": "好", "human_note": ""},
        },
        "tags": {"form": "短故事", "valence": "正向"},
        "usage_scope": "主体",
        "carrier": "文字",
        "insertion": "允许",
        "insertion_note": "可文字植入",
        "constraints": ["不出现竞品名"],
        "has_unresolved_conflict": False,
        "elements": [
            {
                "element_id": "TH-DATING-101-E1",
                "role": "故事结构",
                "mechanism": "微小体贴动作建立好感",
                "pattern": "Small thoughtful gesture ({detail}) -> immediate warmth.",
                "evidence": "首帖全文",
            }
        ],
    }


def _all_yes_cl2() -> CL2ManualAnswers:
    return CL2ManualAnswers(
        can_understand_original=True,
        analysis_grounded_in_archive=True,
        passes_safety_exclusions=True,
        no_brand_safety_risk=True,
    )


def test_cl1_valid_case_passes(db_session: Session) -> None:
    cand = ReferenceCaseCandidateInput.model_validate(_base_case_dict())
    res = run_cl1_checks(cand, db=db_session, check_url_live=False)
    assert res.passed is True
    assert res.failed_codes == []
    assert len(res.items) == 10


@pytest.mark.parametrize(
    ("mutator", "expected_code"),
    [
        (lambda d: d.__setitem__("human_confirmation", "待校验"), "CL1-01"),
        (lambda d: d["assessment"]["interaction"].__setitem__("human", "差"), "CL1-02"),
        (lambda d: d["assessment"]["adaptation"].__setitem__("human", "超级好"), "CL1-02"),
        (lambda d: d.__setitem__("url", "not-a-url"), "CL1-03"),
        (lambda d: d.__setitem__("post_date", "2026/10/01"), "CL1-04"),
        (lambda d: d.__setitem__("market", "UK"), "CL1-05"),
        (lambda d: d["tags"].__setitem__("valence", "未知"), "CL1-06"),
        (lambda d: d.__setitem__("case_id", "INVALID-1"), "CL1-07"),
        (lambda d: d.__setitem__("has_unresolved_conflict", True), "CL1-08"),
        (
            lambda d: (d["tags"].__setitem__("valence", "负向"), d.__setitem__("insertion", "允许")),
            "CL1-08",
        ),
        (lambda d: d["assessment"]["interaction"].__setitem__("ai_note", "注意：未读全评论"), "CL1-09"),
        (lambda d: d["assessment"]["resonance"].__setitem__("ai_note", "评论区大量用户共鸣"), "CL1-10"),
        (
            lambda d: d["elements"].append(
                {
                    "element_id": "TH-DATING-101-E2",
                    "role": "评论入口",
                    "mechanism": "引发讨论",
                    "pattern": "Ask readers",
                    "evidence": "首帖",
                }
            ),
            "CL1-10",
        ),
    ],
)
def test_cl1_individual_failures(db_session: Session, mutator, expected_code: str) -> None:
    data = deepcopy(_base_case_dict())
    mutator(data)
    cand = ReferenceCaseCandidateInput.model_validate(data)
    res = run_cl1_checks(cand, db=db_session, check_url_live=False)
    assert res.passed is False
    assert expected_code in res.failed_codes


def test_cl2_negative_library_routing_and_cl3_override(db_session: Session) -> None:
    # CL-4: CL-1 通过但 CL-2 勾选负例库
    neg_data = deepcopy(_base_case_dict())
    neg_data["case_id"] = "TH-DATING-004"
    neg_data["elements"][0]["element_id"] = "TH-DATING-004-E1"
    neg_cand = ReferenceCaseCandidateInput.model_validate(neg_data)
    cl2_neg = CL2ManualAnswers(
        can_understand_original=True,
        analysis_grounded_in_archive=True,
        passes_safety_exclusions=True,
        no_brand_safety_risk=False,
        route_to_negative_library=True,
        reviewer_note="典型品牌安全负例，进入负例库做对照",
    )
    case_obj, cl1_res, audit = admit_case(db_session, neg_cand, cl2_neg, check_url_live=False)
    assert cl1_res.passed is True
    assert case_obj is not None
    assert case_obj.status == "NEGATIVE"
    assert audit.action == "NEGATIVE"

    # CL-3: 模拟 CL1-10 误判后人工特批放行并留痕
    ov_data = deepcopy(_base_case_dict())
    ov_data["case_id"] = "TH-DATING-102"
    ov_data["elements"][0]["element_id"] = "TH-DATING-102-E1"
    ov_data["assessment"]["resonance"]["ai_note"] = "评论区引发共鸣（误判示例）"
    ov_cand = ReferenceCaseCandidateInput.model_validate(ov_data)
    ov_case, ov_cl1, ov_audit = override_admit_case(
        db_session,
        ov_cand,
        _all_yes_cl2(),
        override_reason="人工复核原帖确认该句仅为总结首帖情绪，未依赖未存档评论",
        operator="alice",
        check_url_live=False,
    )
    assert ov_cl1.passed is False
    assert "CL1-10" in ov_cl1.failed_codes
    assert ov_case.status == "ADMITTED"
    assert ov_audit.action == "OVERRIDE"
    assert ov_audit.override_failed_items == ["CL1-10"]
    assert ov_audit.operator == "alice"

    audits = db_session.scalars(select(CaseAdmissionAudit).where(CaseAdmissionAudit.case_id == "TH-DATING-102")).all()
    assert len(audits) == 1
    assert db_session.get(ReferenceCase, "TH-DATING-102") is not None
