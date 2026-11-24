from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.account import Account, Persona
from app.models.brand import Brand
from app.models.case import ReferenceCase
from app.schemas.brand import BrandCreate
from app.schemas.case import CL2ManualAnswers, ReferenceCaseCandidateInput
from app.schemas.persona import PersonaCreate
from app.services.admission import admit_case

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SEED_CASES_PATH = REPO_ROOT / "case-library" / "seed-v1" / "cases.json"
DEFAULT_CASE_RULES_MD_PATH = REPO_ROOT / "doc" / "case-library.md"
DEFAULT_BRAND_JSON_PATH = REPO_ROOT / "doc" / "Brand 配置 JSON 示例.json"
DEFAULT_PERSONA_JSON_PATH = REPO_ROOT / "doc" / "Persona配置json示例.json"


def load_case_library_rules_summary(rules_path: Path = DEFAULT_CASE_RULES_MD_PATH) -> list[str]:
    """Extract key operational rules from doc/case-library.md into structured brand dos/donts."""

    if not rules_path.exists():
        return []
    text = rules_path.read_text(encoding="utf-8")
    extracted: list[str] = []
    if "the guy from Duet" in text:
        extracted.append("不得默认反复使用 'the guy from Duet' / 'the girl from Duet' 或同义来源标签")
    if "INSERTION LANGUAGE LIBRARY" in text:
        extracted.append("品牌植入需在多种自然形式间轮换（回忆起点、时间线节点、句尾来源、界面证据等）")
    if "概念脚本" in text:
        extracted.append("缺少真实用户素材时标为概念稿，不得伪装成真实见证")
    return extracted


def load_brand_from_json(db: Session, json_path: Path = DEFAULT_BRAND_JSON_PATH) -> Brand:
    raw = json.loads(json_path.read_text(encoding="utf-8"))
    payload = BrandCreate.model_validate(raw)

    extra_rules = load_case_library_rules_summary()
    merged_dos = list(dict.fromkeys([*payload.dos, *extra_rules]))

    existing = db.get(Brand, payload.brand_id)
    if existing is not None:
        existing.dos = list(dict.fromkeys([*(existing.dos or []), *extra_rules]))
        db.commit()
        db.refresh(existing)
        return existing

    brand = Brand(
        brand_id=payload.brand_id,
        version=payload.version,
        name=payload.name,
        market=payload.market,
        language=payload.language,
        mission=payload.mission,
        core_values=payload.core_values,
        brand_tone=payload.brand_tone,
        target_audience=payload.target_audience,
        brand_messages=[m.model_dump() for m in payload.brand_messages],
        dos=merged_dos,
        donts=payload.donts,
        forbidden_competitors=payload.forbidden_competitors,
        safety_exclusions=payload.safety_exclusions,
        verified_features=[f.model_dump() for f in payload.verified_features],
        visual_assets=payload.visual_assets,
    )
    db.add(brand)
    db.commit()
    db.refresh(brand)
    return brand


def load_persona_from_json(db: Session, json_path: Path = DEFAULT_PERSONA_JSON_PATH) -> Persona:
    raw = json.loads(json_path.read_text(encoding="utf-8"))
    payload = PersonaCreate.model_validate(raw)

    account_id = payload.account_id
    configured_handle = settings.threads_test_handle.strip().lstrip("@") or payload.persona_id.replace("-", "_")
    configured_token = settings.threads_access_token.strip() or "placeholder_dev_token"

    if account_id:
        account = db.get(Account, account_id)
        if account is None:
            account = Account(
                id=account_id,
                handle=f"@{configured_handle}",
                display_name=payload.display_name,
                oauth_access_token=configured_token,
                oauth_token_expires_at=datetime.now(timezone.utc) + timedelta(days=60),
                status="ACTIVE",
            )
            db.add(account)
            db.flush()
        else:
            account.handle = f"@{configured_handle}"
            if settings.threads_access_token.strip():
                account.oauth_access_token = configured_token
                account.oauth_token_expires_at = datetime.now(timezone.utc) + timedelta(days=60)
            db.flush()

    existing = db.scalar(select(Persona).where(Persona.persona_key == payload.persona_id))
    if existing is not None:
        db.commit()
        db.refresh(existing)
        return existing

    tone_instructions = payload.tone_instructions or (
        f"Backstory: {payload.backstory}. Traits: {', '.join(payload.personality_traits)}."
    )
    persona = Persona(
        persona_key=payload.persona_id,
        version=payload.version,
        brand_id=payload.brand_id,
        account_id=account_id,
        confirmation_status=payload.confirmation_status,
        name=payload.display_name,
        backstory=payload.backstory,
        personality_traits=payload.personality_traits,
        tone_instructions=tone_instructions,
        writing_style=payload.writing_style,
        allowed_genres=payload.allowed_genres,
        allowed_skeletons=payload.allowed_skeletons,
        must_avoid_topics=payload.must_avoid,
        pr_ratio_cap=payload.pr_ratio_cap,
        publish_policy=payload.publish_policy,
    )
    db.add(persona)
    db.commit()
    db.refresh(persona)
    return persona


def load_seed_cases(
    db: Session,
    seed_path: Path = DEFAULT_SEED_CASES_PATH,
    *,
    operator: str = "seed-loader",
) -> dict[str, int]:
    """Load seed-v1 cases through the official CL-1 + CL-2 admission pipeline."""

    raw = json.loads(seed_path.read_text(encoding="utf-8"))
    cases_raw = raw.get("cases", [])

    admitted = 0
    skipped = 0
    failed = 0

    all_yes = CL2ManualAnswers(
        can_understand_original=True,
        analysis_grounded_in_archive=True,
        passes_safety_exclusions=True,
        no_brand_safety_risk=True,
        reviewer_note="seed-v1 人工核对通过",
    )

    for item in cases_raw:
        candidate = ReferenceCaseCandidateInput.model_validate(item)
        if db.get(ReferenceCase, candidate.case_id) is not None:
            skipped += 1
            continue
        case_obj, cl1_result, _ = admit_case(
            db,
            candidate,
            all_yes,
            operator=operator,
            campaign_market=raw.get("market", "US"),
            check_url_live=False,
        )
        if case_obj is not None and cl1_result.passed:
            admitted += 1
        else:
            failed += 1

    return {"total": len(cases_raw), "admitted": admitted, "skipped": skipped, "failed": failed}
