"""AI Daily-Life Autopilot Service: independent daily-life generation, scheduling, human rescue & auto-finalization."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import logging
import random
import uuid
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.account import Account, DEFAULT_AUTOPILOT_CONFIG, Persona
from app.models.autopilot import HotTopic
from app.models.brand import Brand
from app.models.candidate import Candidate
from app.models.memory_engage import PostMemory
from app.models.publish import PublishTask
from app.schemas.generation import GeneratedDraft, GenerationPlan
from app.services.hot_topics import fetch_city_weather
from app.services.life_bible_and_facts import (
    build_fact_context_for_generation,
    draft_life_bible_for_persona,
    extract_and_record_facts_from_post,
    run_daily_life_consistency_checks,
    sync_canon_facts_from_life_bible,
)
from app.services.llm_gateway import record_llm_usage, resolve_tenant_llm_route
from app.services.llm_provider import RuleBasedMockLLMProvider, get_llm_provider
from app.services.quality_gate import run_quality_gate_pipeline
from app.services.review import discard_candidate
from app.services.scheduling import recommend_account_slot

logger = logging.getLogger("threads.autopilot")

# Rich persona-aware offline daily-life templates (strictly zero dating / zero brand mentions)
_DAILY_LIFE_TEMPLATES: dict[str, list[str]] = {
    "muay_thai": [
        "coach added three extra rounds of pad work tonight because everyone kept checking their phones between sets. my shins are loud about it",
        "the weirdest confidence boost is walking home after evening sparring with your hair completely wrecked and not caring at all",
        "told myself i would take an easy recovery day and somehow still ended up wrapping my hands at 7pm. zero impulse control",
    ],
    "cat": [
        "the cat decided my keyboard is the warmest square foot in the apartment right when a 5pm deadline hit. currently negotiating custody of the spacebar",
        "bought a $40 plush bed for the cat and watched him immediately fall asleep inside the cardboard shipping box instead",
        "my cat stared straight at me while slowly pushing a pen off the desk. no remorse, just pure management energy",
    ],
    "design_work": [
        "client: can we make the layout feel a bit more effortless\nme, after 14 rounds of kerning adjustments: sure thing",
        "spent twenty minutes picking between two shades of off-white that literally nobody else on earth can tell apart",
        "exported version_final_v4_really_final.pdf and immediately spotted a typo on page one. classic",
    ],
    "bookstores_city": [
        "walked into the neighborhood used bookstore for five minutes to kill time and walked out with three paperbacks i definitely do not have shelf space for",
        "found an old 1980s print manual for $3 on a sidewalk cart today. whoever left it there had immaculate taste",
        "there is nothing better than grabbing a corner coffee after work and watching the street wind down before dusk",
    ],
    "daily_moments": [
        "stopped by the corner market for just oat milk and somehow left with chili oil, two pears, and zero oat milk",
        "that quiet ten-minute walk home after sunset when the street finally cools off fixes about 80 percent of my mood",
        "rearranged one shelf in the living room and now i feel weirdly qualified to give life advice",
    ],
    "work_thoughts": [
        "half of adulthood is opening a spreadsheet, sighing deeply, and deciding you need a fresh cup of coffee before reading row one",
        "wrapped a stubborn project twenty minutes early and stared at the screen like i forgot how free time works",
    ],
    "hobbies_finds": [
        "put on an old vinyl record while making dinner and accidentally turned a 15-minute pasta night into a full evening ritual",
        "tried a new neighborhood spot on a whim tonight and immediately added it to the permanent rotation",
    ],
}


def _apply_casing(text: str, casing: str) -> str:
    if casing == "all_lowercase":
        return text.lower()
    if casing == "sentence_case" and text:
        out = text[0].upper() + text[1:]
        out = out.replace(" i ", " I ").replace(" i'm ", " I'm ").replace(" i've ", " I've ")
        return out
    return text


def _pick_pillar_with_rotation(db: Session, account: Account, life_bible: dict[str, Any]) -> dict[str, Any]:
    pillars = [p for p in (life_bible.get("pillars") or []) if isinstance(p, dict) and p.get("key") != "light_takes_on_trends"]
    if not pillars:
        return {"key": "daily_moments", "label": "城市生活小瞬间", "weight": 1.0}

    recent = list(
        db.scalars(
            select(Candidate.topic_label)
            .where(
                Candidate.account_id == account.id,
                Candidate.lane == "daily_life",
                Candidate.created_at >= datetime.now(timezone.utc) - timedelta(days=7),
            )
        ).all()
    )
    recent_counts: dict[str, int] = {}
    for lbl in recent:
        if lbl:
            recent_counts[lbl] = recent_counts.get(lbl, 0) + 1

    # Favor pillars with largest weight-vs-recent-usage deficit
    scored = []
    for p in pillars:
        label = str(p.get("label") or p.get("key"))
        used = recent_counts.get(label, 0)
        score = float(p.get("weight") or 0.2) / (1 + used * 1.5) + random.uniform(0.0, 0.08)
        scored.append((score, p))
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[0][1]


def _call_live_daily_life_llm(
    db: Session,
    *,
    account: Account,
    persona: Persona,
    life_bible: dict[str, Any],
    fact_ctx: dict[str, Any],
    topic_desc: str,
    local_time_label: str,
    weather_summary: str | None,
    hot_topic: HotTopic | None,
) -> dict[str, Any] | None:
    """Single structured JSON LLM call returning {body, introduced_facts, comment_angles}."""
    route = resolve_tenant_llm_route(db, account.tenant_id)
    if route.provider == "mock" or not route.api_key:
        return None

    casing = str((life_bible.get("voice") or {}).get("casing") or (persona.writing_style or {}).get("casing") or "all_lowercase")
    banned = list((life_bible.get("voice") or {}).get("banned_words") or [])
    avoid = list(persona.must_avoid_topics or [])

    sys_prompt = (
        "You write authentic, human-sounding daily-life Threads posts in English for a real person's persona.\n"
        "STRICT RULES:\n"
        "- Zero brand names, zero dating apps, zero hashtags, zero emojis unless ironic, zero AI cliches or moralizing lessons.\n"
        "- Sound like a spontaneous thought or concrete tiny moment (include 1 specific detail: object, place, number, or time).\n"
        "- Under 320 characters. Follow the persona's exact casing style.\n"
        "- Never contradict locked canon facts or recent memories.\n"
        "- Do NOT invent permanent life changes (new pets, new job, moving city, marriage/breakup).\n"
        "- Return ONLY strict JSON: {\"body\": \"...\", \"introduced_facts\": [{\"category\": \"event\", \"statement\": \"...\", \"durability\": \"one_off\"}], \"comment_angles\": [\"...\"]}"
    )
    user_payload = {
        "persona_name": persona.name,
        "backstory": persona.backstory[:400],
        "tone": persona.tone_instructions[:300],
        "casing": casing,
        "locked_canon_facts": fact_ctx["locked_facts"],
        "recent_facts": fact_ctx["recent_facts"],
        "recent_openings_do_not_repeat": fact_ctx["recent_openings"][:10],
        "banned_words": banned,
        "avoid_topics": avoid,
        "local_publish_time": local_time_label,
        "local_weather": weather_summary,
        "topic_direction": topic_desc,
        "hot_topic_context": (
            {"title": hot_topic.title, "summary": hot_topic.summary, "rule": "Mention lightly from persona daily perspective, do NOT summarize news or take political sides."}
            if hot_topic
            else None
        ),
    }

    try:
        with httpx.Client(timeout=25.0) as client:
            if route.provider == "anthropic":
                resp = client.post(
                    f"{route.base_url.rstrip('/')}/messages",
                    headers={
                        "x-api-key": route.api_key,
                        "anthropic-version": "2023-06-01",
                        "content-type": "application/json",
                    },
                    json={
                        "model": route.model,
                        "max_tokens": 450,
                        "system": sys_prompt,
                        "messages": [{"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)}],
                    },
                )
                resp.raise_for_status()
                raw_text = (((resp.json().get("content") or [{}])[0]).get("text") or "").strip()
                usage = resp.json().get("usage") or {}
                in_tok = int(usage.get("input_tokens") or 0)
                out_tok = int(usage.get("output_tokens") or 0)
            else:
                resp = client.post(
                    f"{route.base_url.rstrip('/')}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {route.api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": route.model,
                        "temperature": 0.85,
                        "response_format": {"type": "json_object"},
                        "messages": [
                            {"role": "system", "content": sys_prompt},
                            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
                        ],
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                raw_text = ((((data.get("choices") or [{}])[0]).get("message") or {}).get("content") or "").strip()
                usage = data.get("usage") or {}
                in_tok = int(usage.get("prompt_tokens") or 0)
                out_tok = int(usage.get("completion_tokens") or 0)

        record_llm_usage(
            db,
            route=route,
            operation="daily_autopilot",
            prompt_tokens=in_tok,
            completion_tokens=out_tok,
            latency_ms=0,
        )

        # Strip optional markdown fence
        if raw_text.startswith("```"):
            raw_text = raw_text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
        parsed = json.loads(raw_text)
        if isinstance(parsed, dict) and str(parsed.get("body") or "").strip():
            return parsed
    except Exception as exc:
        logger.warning("Live daily-life LLM call failed, falling back to rule templates: %s", exc)
    return None


def _generate_mock_daily_life(
    *,
    persona: Persona,
    life_bible: dict[str, Any],
    pillar_key: str,
    hot_topic: HotTopic | None,
    custom_topic: str | None,
    weather_info: dict[str, Any] | None,
    exclude_bodies: set[str],
) -> dict[str, Any]:
    casing = str((life_bible.get("voice") or {}).get("casing") or (persona.writing_style or {}).get("casing") or "all_lowercase")

    if hot_topic is not None:
        templates = [
            f"everyone around me was talking about {hot_topic.title.lower()} today and somehow i ended up hearing three completely different takes before finishing one coffee",
            f"heard two people at the corner spot passionately debating {hot_topic.title.lower()} tonight. honestly impressive commitment for a weeknight",
            f"every feed i opened today had {hot_topic.title.lower()} on it, meanwhile i am just trying to figure out what to cook for dinner",
        ]
        chosen = random.choice(templates)
        return {
            "body": _apply_casing(chosen, casing),
            "introduced_facts": [],
            "comment_angles": ["轻描淡写聊一句真实生活反差"],
        }

    if custom_topic and custom_topic.strip():
        clean_t = custom_topic.strip()
        chosen = f"been thinking about {clean_t} all evening after work. funny how one tiny detail can quietly reset your whole mood"
        return {
            "body": _apply_casing(chosen, casing),
            "introduced_facts": [],
            "comment_angles": ["顺着生活细节自然接话"],
        }

    pool = list(_DAILY_LIFE_TEMPLATES.get(pillar_key) or _DAILY_LIFE_TEMPLATES["daily_moments"])
    if weather_info and weather_info.get("condition") in {"rainy", "snowy"}:
        city = weather_info.get("city", "the city")
        pool.append(
            f"{weather_info['condition']} evening in {city.lower()} means zero guilt about canceling plans and making soup at home"
        )

    fresh = [t for t in pool if _apply_casing(t, casing).strip().lower() not in exclude_bodies]
    chosen = random.choice(fresh or pool)
    # Add tiny unique variation if all pool templates were recently used
    if _apply_casing(chosen, casing).strip().lower() in exclude_bodies:
        chosen = f"{chosen} ({random.choice(['no regrets', 'honestly fair', 'worth it', 'classic weeknight'])})"

    return {
        "body": _apply_casing(chosen, casing),
        "introduced_facts": [],
        "comment_angles": ["用轻松口吻和评论区自然聊两句"],
    }


def _resolve_brand_for_account(db: Session, account: Account, persona: Persona) -> Brand:
    bid = persona.brand_id or account.brand_id
    brand = db.get(Brand, bid) if bid else None
    if brand is None:
        brand = db.scalar(select(Brand).order_by(Brand.created_at.asc()))
    if brand is None:
        # Synthetic ephemeral brand object for pure daily-life checks when workspace has no brand yet
        brand = Brand(brand_id="daily-generic", slug="daily-generic", name="", market="US", category="Lifestyle")
    return brand


def generate_daily_life_candidate(
    db: Session,
    *,
    account: Account,
    persona: Persona,
    scheduled_dt: datetime | None = None,
    hot_topic: HotTopic | None = None,
    custom_topic: str | None = None,
    origin: str = "AUTOPILOT",
    slot_group_id: str | None = None,
    created_by_user_id: str | None = None,
    exclude_bodies: set[str] | None = None,
) -> Candidate:
    """Generate a single daily-life post candidate (independent from dating cases), run QC + consistency checks."""
    # Auto-bootstrap life_bible if persona doesn't have one yet
    if not persona.life_bible:
        mems = list(
            db.scalars(
                select(PostMemory)
                .where(PostMemory.account_id == account.id)
                .order_by(PostMemory.created_at.desc())
                .limit(8)
            ).all()
        )
        persona.life_bible = draft_life_bible_for_persona(persona, mems)
        sync_canon_facts_from_life_bible(db, persona)
        db.flush()

    life_bible = dict(persona.life_bible or {})
    fact_ctx = build_fact_context_for_generation(db, persona)

    # Determine topic source & label
    pillar = _pick_pillar_with_rotation(db, account, life_bible)
    if hot_topic is not None:
        topic_source = "hot_topic"
        topic_label = hot_topic.title[:200]
        topic_desc = f"Trending topic: {hot_topic.title} — {hot_topic.summary}"
    elif custom_topic and custom_topic.strip():
        topic_source = "manual"
        topic_label = custom_topic.strip()[:200]
        topic_desc = custom_topic.strip()
    else:
        topic_source = "pillar"
        topic_label = str(pillar.get("label") or pillar.get("key"))
        topic_desc = f"Persona daily life pillar: {topic_label} ({pillar.get('key')})"

    # Local time & weather context (non-blocking)
    tz_name = account.timezone or "America/New_York"
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("America/New_York")
    ref_dt = scheduled_dt or datetime.now(timezone.utc)
    ref_utc = ref_dt if ref_dt.tzinfo else ref_dt.replace(tzinfo=timezone.utc)
    local_dt = ref_utc.astimezone(tz)
    local_time_label = local_dt.strftime("%A %Y-%m-%d %H:%M %Z")

    city_hint = next(
        (str(c.get("value")) for c in (life_bible.get("canon") or []) if isinstance(c, dict) and c.get("key") == "city"),
        tz_name,
    )
    weather_info = fetch_city_weather(city_hint)

    # Generate via live LLM or rich mock fallback
    used_bodies = set(exclude_bodies or set())
    for prev_body in db.scalars(
        select(Candidate.body)
        .where(Candidate.account_id == account.id, Candidate.review_status != "DISCARDED")
        .order_by(Candidate.created_at.desc())
        .limit(15)
    ).all():
        if prev_body:
            used_bodies.add(prev_body.strip().lower())

    llm_out = _call_live_daily_life_llm(
        db,
        account=account,
        persona=persona,
        life_bible=life_bible,
        fact_ctx=fact_ctx,
        topic_desc=topic_desc,
        local_time_label=local_time_label,
        weather_summary=weather_info["summary"] if weather_info else None,
        hot_topic=hot_topic,
    )
    if llm_out is None:
        llm_out = _generate_mock_daily_life(
            persona=persona,
            life_bible=life_bible,
            pillar_key=str(pillar.get("key") or "daily_moments"),
            hot_topic=hot_topic,
            custom_topic=custom_topic,
            weather_info=weather_info,
            exclude_bodies=used_bodies,
        )

    body = str(llm_out.get("body") or "").strip()
    introduced_facts = list(llm_out.get("introduced_facts") or [])
    comment_angles = [str(a) for a in (llm_out.get("comment_angles") or [])][:3]

    # Run core L1/L2(BRAND-0)/L3 QC in daily_life lane
    brand = _resolve_brand_for_account(db, account, persona)
    plan = GenerationPlan(
        plan_id=f"daily-{uuid.uuid4().hex[:10]}",
        brand_id=brand.brand_id,
        persona_id=persona.id,
        persona_key=persona.persona_key,
        account_id=account.id,
        genre="short-story",
        topic=topic_label,
        skeleton_case_id="",
        skeleton_usage_scope="主体",
        skeleton_valence="正向",
        skeleton_insertion="允许",
        post_type="日常贴",
        embed_carrier="无",
        is_concept=True,
        weekly_pr_cap=4,
        weekly_pr_used=0,
        elements=[],
        inherited_constraints=[],
    )
    draft = GeneratedDraft(
        body=body,
        embed_carrier="无",
        references=[],
        is_concept=True,
        needs_product_check=False,
        comment_angles=comment_angles,
    )
    provider = get_llm_provider() if settings.llm_provider != "mock" else RuleBasedMockLLMProvider()
    final_draft, qc_report = run_quality_gate_pipeline(
        db, draft, plan, brand, persona, provider, allow_rewrite=True, lane="daily_life"
    )

    # Run Daily-Life Consistency Suite (CONS-1..4, VOICE-1, DUP-1, HOT-1)
    cons = run_daily_life_consistency_checks(
        db,
        persona=persona,
        account=account,
        body=final_draft.body,
        scheduled_dt=scheduled_dt,
        weather_info=weather_info,
        hot_topic=hot_topic,
        introduced_facts=introduced_facts,
    )

    # Merge consistency checks into gate_report for unified UI display
    report_dict = qc_report.model_dump()
    report_dict["consistency"] = cons
    report_dict["weather"] = weather_info
    overall_passed = bool(qc_report.passed and cons["passed"])
    report_dict["passed"] = overall_passed

    risk_level = cons["risk_level"]
    risk_reasons = list(cons["risk_reasons"])
    if not qc_report.passed:
        risk_level = "high"
        failed_qc = [c.message for c in qc_report.checks if not c.passed]
        risk_reasons = failed_qc + risk_reasons

    cand = Candidate(
        created_by_user_id=created_by_user_id,
        account_id=account.id,
        persona_id=persona.id,
        genre="short-story",
        post_type="日常贴",
        body=final_draft.body,
        embed_carrier="无",
        references_data=[],
        inherited_constraints=[],
        is_concept=True,
        needs_product_check=False,
        comment_angles=final_draft.comment_angles,
        ai_flavor_score=qc_report.ai_flavor_score,
        gate_report=report_dict,
        brand_version=brand.version if brand.version else 1,
        review_status="PENDING_REVIEW" if overall_passed else "GATE_BLOCKED",
        origin=origin,
        lane="daily_life",
        topic_source=topic_source,
        topic_label=topic_label,
        hot_topic_id=hot_topic.id if hot_topic else None,
        risk_level=risk_level,
        risk_reasons=risk_reasons,
        introduced_facts=introduced_facts,
        human_edited=False,
        slot_group_id=slot_group_id,
    )
    db.add(cand)
    db.flush()
    return cand


def _resolve_persona_for_account(db: Session, account: Account) -> Persona | None:
    persona = db.scalar(
        select(Persona).where(Persona.account_id == account.id).order_by(Persona.updated_at.desc())
    )
    if persona is not None:
        return persona
    # Fallback: pick first persona in workspace if not explicitly bound yet
    return db.scalar(select(Persona).order_by(Persona.created_at.asc()))


def generate_autopilot_slot(
    db: Session,
    account: Account,
    *,
    target_date: date | None = None,
    hot_topic_id: str | None = None,
    custom_topic: str | None = None,
    actor_user_id: str | None = None,
) -> dict[str, Any]:
    """Generate primary + optional backup daily-life candidate and schedule an AWAITING_APPROVAL PublishTask."""
    persona = _resolve_persona_for_account(db, account)
    if persona is None:
        raise ValueError(f"账号 {account.handle} 尚未绑定或创建人设，请先在「人设」页创建人设")

    hot_topic: HotTopic | None = None
    if hot_topic_id:
        hot_topic = db.get(HotTopic, hot_topic_id)
        if hot_topic is None or hot_topic.status == "blocked":
            raise ValueError("指定的热点不存在或已被安全封禁")

    cfg = {**DEFAULT_AUTOPILOT_CONFIG, **(account.autopilot_config or {})}
    slot = recommend_account_slot(db, account, target_date=target_date)
    scheduled_dt: datetime = slot["recommended_dt"]
    deadline_mins = max(5, int(cfg.get("deadline_minutes_before", 30)))
    deadline_dt = scheduled_dt - timedelta(minutes=deadline_mins)
    slot_group_id = f"grp-{uuid.uuid4().hex[:10]}"

    primary = generate_daily_life_candidate(
        db,
        account=account,
        persona=persona,
        scheduled_dt=scheduled_dt,
        hot_topic=hot_topic,
        custom_topic=custom_topic,
        origin="AUTOPILOT",
        slot_group_id=slot_group_id,
        created_by_user_id=actor_user_id,
    )

    backups: list[Candidate] = []
    backup_count = max(0, min(2, int(cfg.get("backup_count", 1))))
    exclude = {primary.body.strip().lower()}
    for _ in range(backup_count):
        b = generate_daily_life_candidate(
            db,
            account=account,
            persona=persona,
            scheduled_dt=scheduled_dt,
            hot_topic=None,  # Backup is always safe lifestyle pillar
            custom_topic=None,
            origin="AUTOPILOT",
            slot_group_id=slot_group_id,
            created_by_user_id=actor_user_id,
            exclude_bodies=exclude,
        )
        exclude.add(b.body.strip().lower())
        backups.append(b)

    latest_pub = hot_topic.expires_at if (hot_topic and hot_topic.expires_at) else None
    task = PublishTask(
        candidate_id=primary.id,
        account_id=account.id,
        idempotency_key=f"auto-{account.id[:8]}-{slot['local_date']}-{uuid.uuid4().hex[:6]}",
        scheduled_at=scheduled_dt,
        jitter_minutes=int(slot.get("jitter_minutes", 0)),
        latest_publish_at=latest_pub,
        brand_version=primary.brand_version,
        persona_version=persona.version,
        status="AWAITING_APPROVAL",
        slot_key=slot["slot_key"],
        approval_state="AWAITING",
        approval_deadline_at=deadline_dt,
    )
    db.add(task)
    db.commit()
    db.refresh(primary)
    db.refresh(task)
    return {"task": task, "primary": primary, "backups": backups, "slot": slot}


def save_daily_draft(
    db: Session,
    candidate_id: str,
    *,
    body: str,
    edit_note: str = "人工精修保存",
) -> Candidate:
    """Save human edits verbatim (ZERO AI rewriting), re-run QC + consistency checks, preserve history."""
    cand = db.get(Candidate, candidate_id)
    if cand is None:
        raise KeyError(f"Candidate '{candidate_id}' not found")

    history = list(cand.version_history or [])
    history.append(
        {
            "version": len(history) + 1,
            "action": "manual_save",
            "note": edit_note,
            "body": cand.body,
            "ai_flavor_score": cand.ai_flavor_score,
            "saved_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    cand.version_history = history
    cand.body = body.strip()
    cand.human_edited = True

    persona = db.get(Persona, cand.persona_id) if cand.persona_id else None
    account = db.get(Account, cand.account_id) if cand.account_id else None
    task = db.scalar(
        select(PublishTask)
        .where(PublishTask.candidate_id == cand.id)
        .order_by(PublishTask.created_at.desc())
    )
    hot_topic = db.get(HotTopic, cand.hot_topic_id) if cand.hot_topic_id else None

    if persona is not None:
        brand = _resolve_brand_for_account(db, account, persona) if account else None
        if brand is not None:
            plan = GenerationPlan(
                plan_id=f"save-{cand.id[:8]}",
                brand_id=brand.brand_id,
                persona_id=persona.id,
                persona_key=persona.persona_key,
                account_id=cand.account_id,
                genre=cand.genre,  # type: ignore[arg-type]
                topic=cand.topic_label or "daily-edit",
                skeleton_case_id="",
                skeleton_usage_scope="主体",
                skeleton_valence="正向",
                skeleton_insertion="允许",
                post_type=cand.post_type,  # type: ignore[arg-type]
                embed_carrier=cand.embed_carrier,  # type: ignore[arg-type]
                is_concept=cand.is_concept,
                weekly_pr_cap=4,
                weekly_pr_used=0,
                elements=[],
                inherited_constraints=[],
            )
            draft = GeneratedDraft(
                body=cand.body,
                embed_carrier=cand.embed_carrier,  # type: ignore[arg-type]
                references=[],
                is_concept=cand.is_concept,
                comment_angles=list(cand.comment_angles or []),
            )
            # allow_rewrite=False strictly preserves user's exact wording
            _, qc_report = run_quality_gate_pipeline(
                db,
                draft,
                plan,
                brand,
                persona,
                RuleBasedMockLLMProvider(),
                allow_rewrite=False,
                lane=cand.lane or "daily_life",
            )
            cons = run_daily_life_consistency_checks(
                db,
                persona=persona,
                account=account,
                body=cand.body,
                scheduled_dt=task.scheduled_at if task else None,
                hot_topic=hot_topic,
                introduced_facts=list(cand.introduced_facts or []),
                exclude_candidate_id=cand.id,
            )
            report_dict = qc_report.model_dump()
            report_dict["consistency"] = cons
            overall_passed = bool(qc_report.passed and cons["passed"])
            report_dict["passed"] = overall_passed
            cand.ai_flavor_score = qc_report.ai_flavor_score
            cand.gate_report = report_dict
            cand.risk_level = "high" if not overall_passed else cons["risk_level"]
            failed_qc = [c.message for c in qc_report.checks if not c.passed]
            cand.risk_reasons = failed_qc + list(cons["risk_reasons"])
            cand.review_status = "PENDING_REVIEW" if overall_passed else "GATE_BLOCKED"

    db.commit()
    db.refresh(cand)
    return cand


def confirm_daily_candidate(
    db: Session,
    candidate_id: str,
    *,
    body: str | None = None,
    accept_setting_changes: bool = False,
    scheduled_at: datetime | None = None,
) -> tuple[Candidate, PublishTask]:
    """Confirm a daily-life candidate (optionally saving edits first) and promote its task to SCHEDULED."""
    if body is not None and body.strip():
        cand = save_daily_draft(db, candidate_id, body=body, edit_note="确认前人工编辑")
    else:
        cand = db.get(Candidate, candidate_id)
        if cand is None:
            raise KeyError(f"Candidate '{candidate_id}' not found")

    if cand.review_status == "GATE_BLOCKED" and not accept_setting_changes:
        raise ValueError("该稿件存在硬性阻断风险，请先修改正文使检查通过后再确认")

    cand.review_status = "APPROVED"

    # If user explicitly confirmed setting changes, persist introduced facts into PersonaFact ledger
    if accept_setting_changes and cand.persona_id:
        persona = db.get(Persona, cand.persona_id)
        extract_and_record_facts_from_post(
            db,
            persona=persona,
            account_id=cand.account_id,
            body=cand.body,
            source_type="manual",
            source_ref_id=cand.id,
            introduced_facts=list(cand.introduced_facts or []),
        )

    task = db.scalar(
        select(PublishTask)
        .where(
            PublishTask.candidate_id == cand.id,
            PublishTask.status.in_(("AWAITING_APPROVAL", "SCHEDULED", "SKIPPED", "FAILED")),
        )
        .order_by(PublishTask.created_at.desc())
    )
    if task is None:
        acc = db.get(Account, cand.account_id) if cand.account_id else None
        if acc is None:
            raise ValueError("缺少关联账号，无法排期")
        slot = recommend_account_slot(db, acc)
        task = PublishTask(
            candidate_id=cand.id,
            account_id=acc.id,
            idempotency_key=f"confirm-{cand.id}",
            scheduled_at=scheduled_at or slot["recommended_dt"],
            status="SCHEDULED",
            slot_key=slot["slot_key"],
            approval_state="APPROVED",
        )
        db.add(task)
    else:
        if scheduled_at is not None:
            task.scheduled_at = scheduled_at
        task.status = "SCHEDULED"
        task.approval_state = "APPROVED"
        task.error_message = None

    db.commit()
    db.refresh(cand)
    db.refresh(task)
    return cand, task


def swap_candidate_with_backup(db: Session, candidate_id: str) -> tuple[Candidate, PublishTask | None]:
    """Swap active slot candidate with another non-discarded backup in the same slot_group_id."""
    current = db.get(Candidate, candidate_id)
    if current is None:
        raise KeyError(f"Candidate '{candidate_id}' not found")
    if not current.slot_group_id:
        raise ValueError("该稿件没有关联的备稿组，请使用「换话题重写」生成新稿")

    siblings = list(
        db.scalars(
            select(Candidate)
            .where(
                Candidate.slot_group_id == current.slot_group_id,
                Candidate.id != current.id,
                Candidate.review_status != "DISCARDED",
            )
            .order_by(Candidate.created_at.asc())
        ).all()
    )
    if not siblings:
        raise ValueError("当前时段没有可用的备稿，请使用「换话题重写」生成新稿")

    replacement = siblings[0]
    task = db.scalar(
        select(PublishTask)
        .where(
            PublishTask.candidate_id == current.id,
            PublishTask.status.in_(("AWAITING_APPROVAL", "SCHEDULED", "SKIPPED")),
        )
        .order_by(PublishTask.created_at.desc())
    )
    if task is not None:
        task.candidate_id = replacement.id
        task.approval_state = "AWAITING"
        if task.status == "SKIPPED":
            task.status = "AWAITING_APPROVAL"
    db.commit()
    db.refresh(replacement)
    if task is not None:
        db.refresh(task)
    return replacement, task


def rewrite_slot_with_new_topic(
    db: Session,
    candidate_id: str,
    *,
    hot_topic_id: str | None = None,
    custom_topic: str | None = None,
    actor_user_id: str | None = None,
) -> tuple[Candidate, PublishTask | None]:
    """Generate a brand-new daily-life draft for the same publish slot, discarding the old draft."""
    old = db.get(Candidate, candidate_id)
    if old is None:
        raise KeyError(f"Candidate '{candidate_id}' not found")
    acc = db.get(Account, old.account_id) if old.account_id else None
    persona = db.get(Persona, old.persona_id) if old.persona_id else (_resolve_persona_for_account(db, acc) if acc else None)
    if acc is None or persona is None:
        raise ValueError("缺少关联账号或人设")

    task = db.scalar(
        select(PublishTask)
        .where(
            PublishTask.candidate_id == old.id,
            PublishTask.status.in_(("AWAITING_APPROVAL", "SCHEDULED", "SKIPPED", "FAILED")),
        )
        .order_by(PublishTask.created_at.desc())
    )
    hot_topic = db.get(HotTopic, hot_topic_id) if hot_topic_id else None
    new_cand = generate_daily_life_candidate(
        db,
        account=acc,
        persona=persona,
        scheduled_dt=task.scheduled_at if task else None,
        hot_topic=hot_topic,
        custom_topic=custom_topic,
        origin="AUTOPILOT",
        slot_group_id=old.slot_group_id or f"grp-{uuid.uuid4().hex[:10]}",
        created_by_user_id=actor_user_id,
        exclude_bodies={old.body.strip().lower()},
    )
    old.review_status = "DISCARDED"
    old.discard_reason = "换话题重写替换"
    old.discarded_at = datetime.now(timezone.utc)

    if task is not None:
        task.candidate_id = new_cand.id
        task.status = "AWAITING_APPROVAL"
        task.approval_state = "AWAITING"
        task.error_message = None
        if hot_topic and hot_topic.expires_at:
            task.latest_publish_at = hot_topic.expires_at

    db.commit()
    db.refresh(new_cand)
    if task is not None:
        db.refresh(task)
    return new_cand, task


def run_autopilot_tick(db: Session, *, now: datetime | None = None) -> dict[str, int]:
    """Scheduled background tick:
    1) Generate daily-life drafts for enabled accounts approaching their advance_hours window;
    2) Finalize AWAITING_APPROVAL tasks past approval_deadline_at (AUTO_APPROVED for low-risk in auto_unless_vetoed mode, else SKIPPED).
    """
    from app.core.tenancy import tenant_context
    from app.services.platform_ops import is_global_publish_kill_switch_enabled

    now = now or datetime.now(timezone.utc)
    ks_on, _ = is_global_publish_kill_switch_enabled(db)
    if ks_on:
        return {"generated": 0, "auto_approved": 0, "skipped": 0, "halted_by_kill_switch": 1}

    generated = 0
    auto_approved = 0
    skipped = 0

    # 1. Auto-generate upcoming slots for accounts with autopilot enabled
    enabled_accounts = list(
        db.scalars(
            select(Account)
            .where(
                Account.status == "ACTIVE",
                Account.autopilot_mode.in_(("review_required", "auto_unless_vetoed")),
            )
            .execution_options(skip_tenant_filter=True)
        ).all()
    )
    for acc in enabled_accounts:
        try:
            with tenant_context(db, tenant_id=acc.tenant_id, workspace_id=acc.workspace_id):
                cfg = {**DEFAULT_AUTOPILOT_CONFIG, **(acc.autopilot_config or {})}
                advance_hours = max(1, int(cfg.get("advance_hours", 18)))
                slot = recommend_account_slot(db, acc, now_utc=now)
                sched_dt: datetime = slot["recommended_dt"]
                if sched_dt <= now + timedelta(hours=advance_hours):
                    # Ensure no existing autopilot task already exists for this slot_key
                    exists = db.scalar(
                        select(PublishTask.id).where(
                            PublishTask.account_id == acc.id,
                            PublishTask.slot_key == slot["slot_key"],
                            PublishTask.status.in_(("AWAITING_APPROVAL", "SCHEDULED", "PUBLISHED")),
                        )
                    )
                    if exists is None:
                        generate_autopilot_slot(db, acc)
                        generated += 1
        except Exception as exc:
            db.rollback()
            logger.warning("Autopilot generation tick failed for %s: %s", acc.handle, exc)

    # 2. Finalize tasks past approval_deadline_at
    due_awaiting = list(
        db.scalars(
            select(PublishTask)
            .where(
                PublishTask.status == "AWAITING_APPROVAL",
                PublishTask.approval_deadline_at.is_not(None),
                PublishTask.approval_deadline_at <= now,
            )
            .execution_options(skip_tenant_filter=True)
        ).all()
    )
    for task in due_awaiting:
        try:
            with tenant_context(db, tenant_id=task.tenant_id, workspace_id=task.workspace_id):
                acc = db.get(Account, task.account_id) if task.account_id else None
                cand = db.get(Candidate, task.candidate_id) if task.candidate_id else None
                if acc is None or cand is None or cand.review_status == "DISCARDED":
                    task.status = "SKIPPED"
                    task.error_message = "关联账号或草稿不可用，已跳过"
                    skipped += 1
                    db.commit()
                    continue

                cfg = {**DEFAULT_AUTOPILOT_CONFIG, **(acc.autopilot_config or {})}
                hot_confirm_flag = bool(
                    cfg.get("hot_topic_requires_confirm", cfg.get("hot_topic_requires_approval", True))
                )
                is_hot_post = bool(cand.hot_topic_id) or cand.topic_source == "hot_topic"
                hot_needs_confirm = hot_confirm_flag and is_hot_post
                can_auto = (
                    acc.autopilot_mode == "auto_unless_vetoed"
                    and cand.risk_level == "low"
                    and cand.review_status != "GATE_BLOCKED"
                    and not hot_needs_confirm
                )
                if can_auto:
                    cand.review_status = "APPROVED"
                    task.status = "SCHEDULED"
                    task.approval_state = "AUTO_APPROVED"
                    auto_approved += 1
                else:
                    task.status = "SKIPPED"
                    reason = (
                        "热点稿需人工确认，截止未处理已安全跳过"
                        if hot_needs_confirm
                        else (
                            f"稿件风险等级为 {cand.risk_level}，截止未确认已安全跳过"
                            if cand.risk_level != "low"
                            else "账号处于「人工确认后发」模式，截止未确认已安全跳过"
                        )
                    )
                    task.error_message = reason
                    skipped += 1
                db.commit()
        except Exception as exc:
            db.rollback()
            logger.warning("Autopilot finalize tick failed for task %s: %s", task.id, exc)

    return {
        "checked": len(enabled_accounts),
        "generated": generated,
        "auto_approved": auto_approved,
        "skipped": skipped,
        "skipped_timeout": skipped,
    }
