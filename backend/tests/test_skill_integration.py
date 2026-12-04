from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy import select

from app.models.account import Persona
from app.models.brand import Brand
from app.models.case import CaseElement, InsertionLanguageSample, ReferenceCase
from app.schemas.generation import GeneratedDraft, GenerationPlanRequest
from app.services.assembly import build_generation_plan
from app.services.asset_renderer import AssetRenderer
from app.services.llm_provider import RuleBasedMockLLMProvider
from app.services.memory import record_post_memory
from app.services.quality_gate import run_quality_gate_pipeline
from app.services.seed_loader import load_brand_from_json, load_persona_from_json, load_seed_cases


def _seed(db):
    load_brand_from_json(db)
    load_persona_from_json(db)
    load_seed_cases(db)


def test_skill_duet_boundary_blocks_fabricated_quiz_and_outputs_self_audit_11(db_session):
    """Duet-Threads-2026-11-25: Block fabricated Match Quiz/algorithm & output concrete QC-4 verdict + 11-item Self-Audit."""
    _seed(db_session)
    brand = db_session.scalar(select(Brand))
    persona = db_session.scalar(select(Persona))
    assert brand is not None and persona is not None

    plan = build_generation_plan(
        db_session,
        GenerationPlanRequest(
            genre="short-story",
            topic="coffee date",
            want_pr=True,
            fit_point="iced matcha",
            seed=42,
        ),
    )
    provider = RuleBasedMockLLMProvider()

    # 1. Fabricated "match quiz" must be blocked at L2 QG-3
    bad_draft = GeneratedDraft(
        body="we matched after taking a match quiz on duet about iced matcha and grabbed coffee.",
        embed_carrier="文字",
        fit_point="iced matcha",
        references=[],
        comment_angles=["a", "b", "c"],
    )
    _, bad_report = run_quality_gate_pipeline(db_session, bad_draft, plan, brand, persona, provider)
    assert bad_report.passed is False
    assert bad_report.blocked_layer == "L2"
    qg3 = next(c for c in bad_report.checks if c.rule_id == "QG-3")
    assert "match quiz" in qg3.message.lower()

    # 2. Clean PR draft passes with concrete QC-4 verdict & 11-item Self-Audit
    clean_draft = provider.generate_draft(plan, brand, persona)
    _, good_report = run_quality_gate_pipeline(db_session, clean_draft, plan, brand, persona, provider)
    assert good_report.passed is True
    assert good_report.brand_substitution_check is not None
    assert "iced matcha" in good_report.brand_substitution_check["verdict"]
    assert len(good_report.self_audit_11) == 11
    by_idx = {item["index"]: item["passed"] for item in good_report.self_audit_11}
    assert by_idx[8] is True   # Brand substitution passed
    assert by_idx[11] is True  # No fabricated Quiz/score/algorithm
    assert sum(1 for item in good_report.self_audit_11 if item["passed"]) >= 10


def test_skill_insertion_language_rotation_case4_and_memory_context(client, db_session):
    """Skill INSERTION LANGUAGE LIBRARY rotation, CASE-4 101+ guard, and MEM-3 memory_context in plan."""
    _seed(db_session)
    persona = db_session.scalar(select(Persona))
    assert persona is not None

    # Seed 2 insertion language samples
    db_session.add(
        InsertionLanguageSample(
            sample_id="IL-016",
            brand_source="Duet",
            is_team_template=True,
            excerpt="matched on the purple smiley app over terrible horror movies.",
            mention_pattern="隐晦称呼",
            mention_position="中段轻带",
            tone="轻快",
            reusable_rule="用隐晦称呼轮换品牌全名",
            avoid="不要重复 the guy from Duet",
            use_count=0,
        )
    )
    # Seed a 101+ AI-only case to confirm CASE-4 excludes it when human-confirmed cases exist
    ai_case = ReferenceCase(
        case_id="TH-DATING-105",
        title_zh="AI-only case 105",
        url="https://www.threads.com/t/105",
        author="@ai105",
        post_date=date(2026, 11, 20),
        human_confirmation="仅AI初评",
        status="ADMITTED",
        source={"first_post": "some post"},
        assessment={"cross_mechanisms": ["小偏好证明契合"]},
        form="短故事",
        valence="正向",
        usage_scope="主体",
        carrier="文字",
        insertion="允许",
    )
    db_session.add(ai_case)
    db_session.flush()
    db_session.add(
        CaseElement(
            element_id="TH-DATING-105-EL-SKEL",
            case_id="TH-DATING-105",
            role="故事结构",
            mechanism="test",
            pattern="test",
            evidence="test",
        )
    )
    if persona.account_id:
        record_post_memory(
            db_session,
            account_id=persona.account_id,
            body="i'm single and live in nyc working from home.",
            commit=False,
        )
    db_session.commit()

    # API exposes insertion samples
    il_resp = client.get("/api/v1/cases/insertion-samples")
    assert il_resp.status_code == 200
    assert any(s["sample_id"] == "IL-016" and s["is_team_template"] is True for s in il_resp.json())

    # Plan attaches insertion_sample, memory_context, and never picks AI-only 105 as PR skeleton
    for s in range(1, 10):
        plan = build_generation_plan(
            db_session,
            GenerationPlanRequest(
                genre="short-story",
                topic="horror movies",
                want_pr=True,
                fit_point="horror movies",
                seed=s,
            ),
        )
        assert plan.skeleton_case_id != "TH-DATING-105"
        assert plan.insertion_sample is not None
        assert plan.insertion_sample["sample_id"] == "IL-016"
        assert len(plan.memory_context) >= 1


def test_skill_duet_chat_renderer_pillow_4x_spec_and_guards(tmp_path: Path):
    """Duet-Threads-2026-11-25 duet-chat-renderer: 1080x1350 + 4320x5400 pure white PNGs, emoji & overflow guards."""
    renderer = AssetRenderer(output_dir=tmp_path)

    # 1. Valid dialogue renders exact 1080x1350 + 4320x5400 4x PNGs
    url = renderer.render(
        "chat-log",
        {
            "messages": [
                {"sender": "me", "text": "are we still on for friday"},
                {"sender": "them", "text": "yes, bringing iced matcha too"},
            ]
        },
    )
    assert url.endswith(".png")
    preview_file = tmp_path / Path(url).name
    hires_file = tmp_path / f"{preview_file.stem}-4x.png"
    assert preview_file.exists()
    assert hires_file.exists()

    with Image.open(preview_file) as img:
        assert img.size == (1080, 1350)
        # Top-left corner must be pure white (#FFFFFF) — no header/logo/gray frame
        assert img.getpixel((10, 10)) == (255, 255, 255)
    with Image.open(hires_file) as img4x:
        assert img4x.size == (4320, 5400)

    # 2. Unsupported emoji must raise ValueError per duet-chat-renderer/SKILL.md
    with pytest.raises(ValueError, match="emoji"):
        renderer.render("chat-log", {"messages": [{"side": "right", "text": "see you tonight 😂"}]})

    # 3. Overflowing dialogue must raise ValueError instead of silently cropping
    long_msgs = [{"side": "left" if i % 2 else "right", "text": "this is a very long chat message line to overflow the 1080x1350 canvas height"} for i in range(25)]
    with pytest.raises(ValueError, match="超出 1080x1350 画布"):
        renderer.render("chat-log", {"messages": long_msgs})
