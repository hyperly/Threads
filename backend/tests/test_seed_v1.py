from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.account import Persona
from app.models.brand import Brand
from app.models.case import CaseElement, ReferenceCase
from app.services.seed_loader import load_brand_from_json, load_persona_from_json, load_seed_cases


def test_seed_v1_and_configs_load_cleanly(db_session: Session) -> None:
    brand = load_brand_from_json(db_session)
    persona = load_persona_from_json(db_session)
    stats = load_seed_cases(db_session)

    assert brand.brand_id == "duet-us"
    assert "Hinge" in brand.forbidden_competitors
    assert persona.persona_key == "persona-ny-maya-01"
    assert persona.brand_id == "duet-us"
    assert persona.pr_ratio_cap == 0.25

    # PRD-v3 §4.1: 10 seed cases, 23 elements
    assert stats == {"total": 10, "admitted": 10, "skipped": 0, "failed": 0}

    cases = db_session.scalars(select(ReferenceCase)).all()
    elements = db_session.scalars(select(CaseElement)).all()
    assert len(cases) == 10
    assert len(elements) == 23

    # Verify exact element role distribution from PRD-v3 §4.1
    role_counts = Counter(e.role for e in elements)
    assert role_counts == {
        "Hook": 4,
        "故事结构": 6,
        "具体细节": 2,
        "语言节奏": 6,
        "视觉证据": 2,
        "评论入口": 3,
    }

    # Verify PR-insertable main skeleton count = 4 (002, 003, 005, 068)
    pr_main_count = db_session.scalar(
        select(func.count(ReferenceCase.case_id)).where(
            ReferenceCase.usage_scope == "主体",
            ReferenceCase.insertion.in_(["允许", "有条件"]),
            ReferenceCase.status == "ADMITTED",
        )
    )
    assert pr_main_count == 4

    # Idempotency check
    stats_again = load_seed_cases(db_session)
    assert stats_again == {"total": 10, "admitted": 0, "skipped": 10, "failed": 0}
