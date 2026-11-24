from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models.case import CaseElement, ReferenceCase
from app.schemas.generation import GenerationPlanRequest
from app.services.assembly import build_generation_plan, compute_element_weight, compute_weekly_pr_cap
from app.services.seed_loader import load_brand_from_json, load_persona_from_json, load_seed_cases


def _seed_all(db: Session) -> None:
    load_brand_from_json(db)
    load_persona_from_json(db)
    load_seed_cases(db)


def test_pr_cap_and_downgrade_rules(db_session: Session) -> None:
    _seed_all(db_session)

    # Seed library has 4 insertable main cases (002, 003, 005, 068)
    cap, used = compute_weekly_pr_cap(db_session, weekly_total_posts=21)
    assert cap == 4
    assert used == 0

    # Want PR without fit_point -> auto downgrade to 日常贴 (GEN-9)
    plan_no_fit = build_generation_plan(
        db_session,
        GenerationPlanRequest(genre="short-story", topic="weekend coffee", want_pr=True, fit_point=None, seed=1),
    )
    assert plan_no_fit.post_type == "日常贴"
    assert plan_no_fit.downgrade_reason is not None

    # Want PR on ask genre (insertion=禁止) -> auto downgrade to 日常贴
    plan_ask = build_generation_plan(
        db_session,
        GenerationPlanRequest(genre="ask", topic="first date green flags", want_pr=True, fit_point="muay thai", seed=2),
    )
    assert plan_ask.post_type == "日常贴"
    assert plan_ask.downgrade_reason is not None

    # Want PR on short-story with valid fit_point -> PR贴
    plan_pr = build_generation_plan(
        db_session,
        GenerationPlanRequest(genre="short-story", topic="work trip", want_pr=True, fit_point="muay thai", seed=3),
    )
    assert plan_pr.post_type == "PR贴"
    assert plan_pr.embed_carrier == "文字"
    assert plan_pr.fit_point == "muay thai"

    # GEN-4: skeleton, aux, and comment entry come from distinct cases
    slot_cases = [(e.slot, e.case_id) for e in plan_pr.elements if e.slot in {"骨架", "辅助", "评论入口"}]
    distinct_ids = {cid for _, cid in slot_cases}
    assert len(distinct_ids) == len(slot_cases)


def test_cl20_skeleton_cooldown_and_element_decay(db_session: Session) -> None:
    _seed_all(db_session)
    now = datetime.now(timezone.utc)

    # Mark TH-DATING-005 as used 2 days ago (within 7-day cooldown)
    c005 = db_session.get(ReferenceCase, "TH-DATING-005")
    assert c005 is not None
    c005.last_used_at = now - timedelta(days=2)

    # Mark element TH-DATING-068-E2 as used 3 times within 14 days -> weight 0.3
    e068 = db_session.get(CaseElement, "TH-DATING-068-E2")
    assert e068 is not None
    e068.use_count = 3
    e068.last_used_at = now - timedelta(days=5)
    db_session.commit()

    assert compute_element_weight(e068, now) == 0.3

    # Build PR short-story plan: 005 must be excluded by 7-day cooldown, leaving 068
    for seed in range(5):
        plan = build_generation_plan(
            db_session,
            GenerationPlanRequest(genre="short-story", topic="dating", want_pr=True, fit_point="bouldering", seed=seed),
            now=now,
        )
        assert plan.skeleton_case_id == "TH-DATING-068"
        assert any("有条件植入要求" in c for c in plan.inherited_constraints)


def test_profile_card_marks_is_concept(db_session: Session) -> None:
    _seed_all(db_session)
    plan = build_generation_plan(
        db_session,
        GenerationPlanRequest(genre="profile-card", topic="sunday brunch", want_pr=True, fit_point="vinyl collecting", seed=7),
    )
    assert plan.is_concept is True
    assert plan.embed_carrier == "界面"
    assert plan.skeleton_case_id == "TH-DATING-002"
