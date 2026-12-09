"""Persona Life Bible drafting, Fact Ledger management, and Daily-Life Consistency Checks (CONS-1..4, VOICE-1, DUP-1, HOT-1)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import re
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account import Account, Persona
from app.models.autopilot import HotTopic, PersonaFact
from app.models.candidate import Candidate
from app.models.memory_engage import PostMemory
from app.services.memory import detect_memory_contradictions, extract_facts_from_text

# Deterministic canon conflict detectors for CONS-1
_PET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("cat", re.compile(r"\b(my cat|my black cat|my kitten|the cat)\b|我的猫|黑猫", re.IGNORECASE)),
    ("dog", re.compile(r"\b(my dog|my puppy|walked my dog|my golden retriever)\b|我的狗|遛狗", re.IGNORECASE)),
]

_LONG_TERM_MUTATION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("location", re.compile(r"\b(moving to|moved to|relocating to|just bought a house in)\b|准备搬去|搬家到", re.IGNORECASE)),
    ("job", re.compile(r"\b(quit my job|got fired|started a new job|new job as)\b|辞职了|换了新工作", re.IGNORECASE)),
    ("pet", re.compile(r"\b(adopted a|got a new dog|got a new cat|got a puppy|got a kitten)\b|领养了一只|新养了", re.IGNORECASE)),
    ("relationship", re.compile(r"\b(got engaged|we'?re engaged|got married|broke up with my|new boyfriend|new girlfriend)\b|订婚了|结婚了", re.IGNORECASE)),
    ("family", re.compile(r"\b(i'?m pregnant|having a baby)\b|怀孕了", re.IGNORECASE)),
]

_MORNING_PHRASES = re.compile(r"\b(just woke up|good morning|morning coffee|woke up early|this morning i just)\b", re.IGNORECASE)
_WEEKDAY_MAP = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}
_WEEKDAY_GREETING_RE = re.compile(
    r"\b(?:happy|it'?s|this)\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
    re.IGNORECASE,
)


def _infer_canon_from_text(text: str) -> list[dict[str, Any]]:
    """Extract starter canon facts from existing persona backstory/traits."""
    canon: list[dict[str, Any]] = []
    lower = (text or "").lower()

    age_m = re.search(r"(\d{2})\s*(?:岁|years?\s*old|yo\b)", text or "", re.IGNORECASE)
    if age_m:
        canon.append({"key": "age", "category": "identity", "value": f"{age_m.group(1)} years old", "locked": True})

    for city_kw, label in (
        ("brooklyn", "Brooklyn, NYC"),
        ("manhattan", "Manhattan, NYC"),
        ("new york", "New York City"),
        ("nyc", "New York City"),
        ("纽约", "New York City"),
        ("布鲁克林", "Brooklyn, NYC"),
        ("los angeles", "Los Angeles"),
        ("洛杉矶", "Los Angeles"),
        ("chicago", "Chicago"),
        ("seattle", "Seattle"),
        ("austin", "Austin"),
        ("london", "London"),
    ):
        if city_kw in lower:
            canon.append({"key": "city", "category": "location", "value": label, "locked": True})
            break

    for job_kw, label in (
        ("graphic designer", "graphic designer"),
        ("平面设计师", "graphic designer"),
        ("product designer", "product designer"),
        ("software engineer", "software engineer"),
        ("程序员", "software engineer"),
        ("architect", "architect"),
        ("photographer", "photographer"),
        ("nurse", "nurse"),
        ("teacher", "teacher"),
        ("marketer", "marketing specialist"),
    ):
        if job_kw in lower:
            canon.append({"key": "job", "category": "work", "value": label, "locked": True})
            break

    if any(k in lower for k in ("黑猫", "black cat")):
        canon.append({"key": "pet", "category": "pet", "value": "one black cat", "locked": True})
    elif any(k in lower for k in ("养猫", "a cat", "two cats")):
        canon.append({"key": "pet", "category": "pet", "value": "cat owner", "locked": True})
    elif any(k in lower for k in ("养狗", "a dog", "golden retriever")):
        canon.append({"key": "pet", "category": "pet", "value": "dog owner", "locked": True})

    if any(k in lower for k in ("单身", "single", "刚结束", "分手")):
        canon.append({"key": "relationship_status", "category": "relationship", "value": "single", "locked": True})

    return canon


def _infer_pillars_from_text(text: str) -> list[dict[str, Any]]:
    lower = (text or "").lower()
    pillars: list[dict[str, Any]] = []
    candidates = [
        ("muay_thai", "泰拳与训练日常", ("泰拳", "muay thai", "boxing", "拳击")),
        ("cat", "养猫日常", ("黑猫", "cat", "猫")),
        ("dog", "遛狗日常", ("dog", "狗")),
        ("design_work", "设计/工作吐槽", ("设计", "designer", "甲方", "client", "agency", "studio")),
        ("bookstores_city", "书店与城市街头", ("书店", "bookstore", "布鲁克林", "brooklyn", "coffee", "咖啡", "vinyl", "黑胶")),
        ("fitness_outdoor", "运动与户外", ("gym", "bouldering", "running", "yoga", "健身", "跑步")),
        ("food_nights", "探店与深夜美食", ("ramen", "food", "夜宵", "美食", "cooking", "做饭")),
    ]
    for key, label, kws in candidates:
        if any(k in lower for k in kws):
            pillars.append({"key": key, "label": label, "weight": 0.2})

    if len(pillars) < 3:
        defaults = [
            ("daily_moments", "城市生活小瞬间", 0.30),
            ("work_thoughts", "工作与日常吐槽", 0.25),
            ("hobbies_finds", "兴趣爱好与小发现", 0.25),
        ]
        existing = {p["key"] for p in pillars}
        for k, lbl, w in defaults:
            if k not in existing:
                pillars.append({"key": k, "label": lbl, "weight": w})

    # Always include light takes on trends pillar
    if not any(p["key"] == "light_takes_on_trends" for p in pillars):
        pillars.append({"key": "light_takes_on_trends", "label": "热点轻评", "weight": 0.15})

    # Normalize weights to sum to 1.0
    total = sum(float(p["weight"]) for p in pillars) or 1.0
    for p in pillars:
        p["weight"] = round(float(p["weight"]) / total, 2)
    return pillars[:6]


def draft_life_bible_for_persona(persona: Persona, recent_memories: list[PostMemory] | None = None) -> dict[str, Any]:
    """Build a structured life_bible draft from existing persona fields + recent posts."""
    mem_text = "\n".join(m.body[:160] for m in (recent_memories or [])[:8])
    combined = f"{persona.name}\n{persona.backstory}\n{' '.join(persona.personality_traits or [])}\n{persona.tone_instructions}\n{mem_text}"

    canon = _infer_canon_from_text(combined)
    pillars = _infer_pillars_from_text(combined)
    ws = dict(persona.writing_style or {})
    casing = str(ws.get("casing") or "all_lowercase")

    return {
        "canon": canon,
        "pillars": pillars,
        "routine": {
            "weekday": "白天工作/创作，晚上安排运动或下班散步",
            "weekend": "逛本地小店、喝咖啡、整理房间与朋友小聚",
        },
        "opinions": [
            "喜欢真诚直接的表达，讨厌假大空的鸡汤与过度营销",
        ],
        "voice": {
            "casing": casing,
            "signature_phrases": [{"text": "honestly", "max_per_5_posts": 1}, {"text": "anyway", "max_per_5_posts": 1}],
            "banned_words": ["slay", "bestie", "delulu", "game-changer"],
        },
        "arcs": [
            {"key": "weekly_routine_progress", "title": "近期个人小目标打卡", "min_gap_days": 5},
        ],
        "invent_policy": {
            "allowed": ["meals", "street_moments", "weather_feelings", "small_purchases", "work_banter"],
            "needs_approval": ["pets", "job", "city", "family", "relationship_status", "health"],
        },
    }


def sync_canon_facts_from_life_bible(db: Session, persona: Persona) -> int:
    """Upsert life_bible.canon entries into persona_facts (locked canon truth).
    Accepts both list-of-dicts format ([{key, category, value, locked}]) and dict format ({city: ...})."""
    bible = dict(persona.life_bible or {})
    raw_canon = bible.get("canon")
    canon_items: list[dict[str, Any]] = []
    if isinstance(raw_canon, list):
        canon_items = [x for x in raw_canon if isinstance(x, dict)]
    elif isinstance(raw_canon, dict):
        cat_map = {
            "city": "location",
            "neighborhood": "location",
            "job": "work",
            "work_schedule": "work",
            "living_situation": "living",
            "pets": "pet",
            "pet": "pet",
            "relationship_status": "relationship",
            "hobbies": "hobby",
            "diet_or_drinks": "preference",
        }
        for k, v in raw_canon.items():
            if isinstance(v, list):
                val_str = ", ".join(str(x).strip() for x in v if str(x).strip())
            else:
                val_str = str(v or "").strip()
            if val_str:
                canon_items.append(
                    {"key": str(k), "category": cat_map.get(str(k), "identity"), "value": val_str, "locked": True}
                )
    if not canon_items:
        return 0

    existing_rows = list(
        db.scalars(
            select(PersonaFact).where(
                PersonaFact.persona_id == persona.id,
                PersonaFact.source_type == "life_bible",
                PersonaFact.status == "active",
            )
        ).all()
    )
    by_key = {r.fact_key: r for r in existing_rows if r.fact_key}
    synced = 0

    for item in canon_items:
        if not isinstance(item, dict):
            continue
        fkey = str(item.get("key") or "").strip().lower()
        val = str(item.get("value") or "").strip()
        if not fkey or not val or val == "待补":
            continue
        cat = str(item.get("category") or "identity").strip()
        locked = bool(item.get("locked", True))
        statement = f"{fkey}: {val}"
        if fkey in by_key:
            row = by_key[fkey]
            row.statement = statement
            row.category = cat
            row.locked = locked
            row.account_id = persona.account_id
        else:
            db.add(
                PersonaFact(
                    persona_id=persona.id,
                    account_id=persona.account_id,
                    category=cat,
                    fact_key=fkey,
                    statement=statement,
                    durability="permanent",
                    source_type="life_bible",
                    status="active",
                    locked=locked,
                )
            )
        synced += 1
    return synced


def extract_and_record_facts_from_post(
    db: Session,
    *,
    persona: Persona | None,
    account_id: str | None,
    body: str,
    source_type: str = "published_post",
    source_ref_id: str | None = None,
    introduced_facts: list[dict[str, Any]] | None = None,
) -> list[PersonaFact]:
    """Persist structured facts from a published post or confirmed reply into persona_facts."""
    if persona is None:
        return []

    created: list[PersonaFact] = []
    existing_stmts = {
        r.statement.strip().lower()
        for r in db.scalars(
            select(PersonaFact).where(PersonaFact.persona_id == persona.id, PersonaFact.status == "active")
        ).all()
    }

    def _add_fact(cat: str, fkey: str | None, stmt: str, durability: str = "long_term") -> None:
        clean = stmt.strip()
        if not clean or clean.lower() in existing_stmts:
            return
        existing_stmts.add(clean.lower())
        row = PersonaFact(
            persona_id=persona.id,
            account_id=account_id or persona.account_id,
            category=cat,
            fact_key=fkey,
            statement=clean,
            durability=durability,
            source_type=source_type,
            source_ref_id=source_ref_id,
            status="active",
            locked=False,
        )
        db.add(row)
        created.append(row)

    # 1. Deterministic regex extractor
    det = extract_facts_from_text(body)
    if det.get("relationship_status"):
        _add_fact("relationship", "relationship_status", f"relationship_status: {det['relationship_status']}")
    if det.get("work_mode"):
        _add_fact("work", "work_mode", f"work_mode: {det['work_mode']}")
    if det.get("city"):
        _add_fact("location", "city", f"city: {det['city']}")

    # 2. Structured introduced_facts produced by daily-life generator
    for item in introduced_facts or []:
        if not isinstance(item, dict):
            continue
        stmt = str(item.get("statement") or "").strip()
        if not stmt:
            continue
        cat = str(item.get("category") or "event").strip()
        dur = str(item.get("durability") or "one_off").strip()
        if dur in {"permanent", "long_term", "temporary"}:
            _add_fact(cat, item.get("fact_key"), stmt, durability=dur)

    return created


def build_fact_context_for_generation(db: Session, persona: Persona) -> dict[str, Any]:
    """Assemble full structured persona context (locked canon + active facts + recent openings) for daily generation."""
    facts = list(
        db.scalars(
            select(PersonaFact)
            .where(PersonaFact.persona_id == persona.id, PersonaFact.status == "active")
            .order_by(PersonaFact.locked.desc(), PersonaFact.created_at.desc())
            .limit(40)
        ).all()
    )
    locked_facts = [f.statement for f in facts if f.locked]
    recent_facts = [f.statement for f in facts if not f.locked][:15]

    recent_openings: list[str] = []
    if persona.account_id:
        mems = list(
            db.scalars(
                select(PostMemory)
                .where(PostMemory.account_id == persona.account_id)
                .order_by(PostMemory.created_at.desc())
                .limit(20)
            ).all()
        )
        for m in mems:
            words = (m.body or "").strip().split()
            if words:
                recent_openings.append(" ".join(words[:6]))

    return {
        "locked_facts": locked_facts,
        "recent_facts": recent_facts,
        "recent_openings": recent_openings,
    }


def run_daily_life_consistency_checks(
    db: Session,
    *,
    persona: Persona,
    account: Account | None,
    body: str,
    scheduled_dt: datetime | None = None,
    weather_info: dict[str, Any] | None = None,
    hot_topic: HotTopic | None = None,
    introduced_facts: list[dict[str, Any]] | None = None,
    exclude_candidate_id: str | None = None,
) -> dict[str, Any]:
    """Run CONS-1 (hard canon), CONS-2 (memory contradiction), CONS-3 (setting change),
    CONS-4 (temporal/weather), VOICE-1 (voice fingerprint), DUP-1 (dedup), and HOT-1 (hot topic safety).
    """
    checks: list[dict[str, Any]] = []
    hard_blockers: list[str] = []
    medium_reasons: list[str] = []
    matched_facts: list[str] = []

    text = (body or "").strip()
    lower = text.lower()
    bible = dict(persona.life_bible or {})

    # Load active + retracted facts (retracted still checked per MEM-5)
    fact_rows = list(
        db.scalars(
            select(PersonaFact)
            .where(PersonaFact.persona_id == persona.id, PersonaFact.status.in_(("active", "retracted")))
            .order_by(PersonaFact.locked.desc(), PersonaFact.created_at.desc())
            .limit(50)
        ).all()
    )

    # --- CONS-1: Hard Canon Conflict ---
    cons1_errors: list[str] = []
    locked_texts = [f.statement.lower() for f in fact_rows if f.locked]
    for c in bible.get("canon") or []:
        if isinstance(c, dict) and c.get("locked") and c.get("value"):
            locked_texts.append(f"{c.get('key', '')}: {c.get('value', '')}".lower())
    locked_blob = " | ".join(locked_texts)

    # Pet canon check
    if "cat" in locked_blob and "dog" not in locked_blob:
        matched_facts.append("pet: cat (locked)")
        if _PET_PATTERNS[1][1].search(text):
            cons1_errors.append("与锁定设定冲突：人设养的是猫，但稿件提到养狗/遛狗")
    elif "dog" in locked_blob and "cat" not in locked_blob:
        matched_facts.append("pet: dog (locked)")
        if _PET_PATTERNS[0][1].search(text):
            cons1_errors.append("与锁定设定冲突：人设养的是狗，但稿件提到养猫")

    # City canon check
    draft_facts = extract_facts_from_text(text)
    draft_city = draft_facts.get("city")
    if draft_city:
        city_map = {
            "new_york": ("brooklyn", "new york", "nyc", "manhattan"),
            "los_angeles": ("los angeles", "la"),
            "chicago": ("chicago",),
            "seattle": ("seattle",),
            "austin": ("austin",),
        }
        locked_city = None
        for cid, kws in city_map.items():
            if any(k in locked_blob for k in kws):
                locked_city = cid
                break
        if locked_city and locked_city != draft_city:
            cons1_errors.append(f"与锁定城市冲突：设定为 {locked_city}，稿件声称住在 {draft_city}")
        elif locked_city:
            matched_facts.append(f"city: {locked_city} (locked)")

    # Relationship canon check
    draft_rel = draft_facts.get("relationship_status")
    if draft_rel and "single" in locked_blob and draft_rel in {"has_boyfriend", "has_girlfriend", "married"}:
        cons1_errors.append(f"与锁定感情状态冲突：设定为单身，稿件提及 {draft_rel}")

    checks.append(
        {
            "rule_id": "CONS-1",
            "passed": len(cons1_errors) == 0,
            "severity": "high" if cons1_errors else "ok",
            "message": "锁定人设硬事实无冲突" if not cons1_errors else "; ".join(cons1_errors),
        }
    )
    hard_blockers.extend(cons1_errors)

    # --- CONS-2: Historical Memory Contradiction (incl. deleted posts) ---
    cons2_errors: list[str] = []
    if account is not None:
        mem_res = detect_memory_contradictions(db, account.id, text)
        for c in mem_res.conflicts:
            cons2_errors.append(
                f"与历史记忆矛盾（{c.conflict_field}: 曾说 '{c.previous_fact}' vs 本稿 '{c.draft_fact}'）"
            )
    checks.append(
        {
            "rule_id": "CONS-2",
            "passed": len(cons2_errors) == 0,
            "severity": "high" if cons2_errors else "ok",
            "message": "与账号历史发帖记忆无矛盾" if not cons2_errors else "; ".join(cons2_errors),
        }
    )
    hard_blockers.extend(cons2_errors)

    # --- CONS-3: Long-Term Setting Mutation ---
    cons3_hits: list[str] = []
    needs_approval_cats = set((bible.get("invent_policy") or {}).get("needs_approval") or ["pets", "job", "city", "family", "relationship_status", "health"])
    for cat, pat in _LONG_TERM_MUTATION_PATTERNS:
        m = pat.search(text)
        if m:
            cons3_hits.append(f"涉及长期设定变化({cat}): '{m.group(0)}'")
    for item in introduced_facts or []:
        if isinstance(item, dict) and str(item.get("durability") or "") in {"permanent", "long_term"}:
            cat = str(item.get("category") or "")
            if cat in needs_approval_cats:
                cons3_hits.append(f"新引入长期事实({cat}): {item.get('statement', '')}")
    checks.append(
        {
            "rule_id": "CONS-3",
            "passed": len(cons3_hits) == 0,
            "severity": "medium" if cons3_hits else "ok",
            "message": "无未确认长期设定变更" if not cons3_hits else "; ".join(cons3_hits),
        }
    )
    medium_reasons.extend(cons3_hits)

    # --- CONS-4: Temporal & Weather Consistency ---
    cons4_errors: list[str] = []
    if scheduled_dt is not None:
        tz_name = (account.timezone if account else "America/New_York") or "America/New_York"
        try:
            tz = ZoneInfo(tz_name)
        except Exception:
            tz = ZoneInfo("America/New_York")
        sched_utc = scheduled_dt if scheduled_dt.tzinfo else scheduled_dt.replace(tzinfo=timezone.utc)
        local_dt = sched_utc.astimezone(tz)

        # Morning phrasing in evening slot
        if local_dt.hour >= 17 and _MORNING_PHRASES.search(text):
            cons4_errors.append(f"时间错位：排期在当地 {local_dt.strftime('%H:%M')}（晚间），但正文包含清晨起床语境")

        # Explicit weekday greeting mismatch
        wm = _WEEKDAY_GREETING_RE.search(text)
        if wm:
            mentioned_day = wm.group(1).lower()
            expected_wd = _WEEKDAY_MAP.get(mentioned_day)
            if expected_wd is not None and expected_wd != local_dt.weekday():
                actual_name = local_dt.strftime("%A")
                cons4_errors.append(f"星期错位：正文写了 '{wm.group(0)}'，但排期当天是 {actual_name}")

        # Weather contradiction
        if weather_info:
            cond = str(weather_info.get("condition") or "")
            temp_f = weather_info.get("temp_f")
            if cond in {"clear", "cloudy"} and temp_f is not None and float(temp_f) >= 68 and re.search(r"\b(snowing|blizzard|freezing cold)\b", lower):
                cons4_errors.append(f"天气穿帮：当地预报 {weather_info.get('summary')}，正文却提到下雪/严寒")
    checks.append(
        {
            "rule_id": "CONS-4",
            "passed": len(cons4_errors) == 0,
            "severity": "high" if cons4_errors else "ok",
            "message": "时间、星期与天气语境一致" if not cons4_errors else "; ".join(cons4_errors),
        }
    )
    hard_blockers.extend(cons4_errors)

    # --- VOICE-1: Voice Fingerprint & Banned Words ---
    voice_warns: list[str] = []
    voice_cfg = dict(bible.get("voice") or {})
    banned_words = list(voice_cfg.get("banned_words") or [])
    for bw in banned_words:
        if bw and re.search(rf"\b{re.escape(bw)}\b", text, re.IGNORECASE):
            voice_warns.append(f"命中人设禁用词 '{bw}'")
    checks.append(
        {
            "rule_id": "VOICE-1",
            "passed": len(voice_warns) == 0,
            "severity": "medium" if voice_warns else "ok",
            "message": "语气指纹与词汇符合人设" if not voice_warns else "; ".join(voice_warns),
        }
    )
    medium_reasons.extend(voice_warns)

    # --- DUP-1: Opening & Similarity Dedup ---
    dup_hits: list[str] = []
    draft_tokens = set(re.findall(r"[a-z0-9']+", lower))
    draft_open = " ".join(re.findall(r"[a-z0-9']+", lower)[:5])
    if account is not None and draft_tokens:
        recent_cands = list(
            db.scalars(
                select(Candidate)
                .where(
                    Candidate.account_id == account.id,
                    Candidate.review_status != "DISCARDED",
                )
                .order_by(Candidate.created_at.desc())
                .limit(25)
            ).all()
        )
        for rc in recent_cands:
            if exclude_candidate_id and rc.id == exclude_candidate_id:
                continue
            rc_words = re.findall(r"[a-z0-9']+", (rc.body or "").lower())
            if not rc_words:
                continue
            rc_open = " ".join(rc_words[:5])
            if draft_open and len(draft_open) >= 12 and draft_open == rc_open:
                dup_hits.append(f"开头与近期稿件 {rc.id[:8]} 完全相同")
                break
            rc_set = set(rc_words)
            overlap = len(draft_tokens & rc_set) / max(1, len(draft_tokens | rc_set))
            if overlap >= 0.72:
                dup_hits.append(f"与近期稿件 {rc.id[:8]} 相似度过高 ({int(overlap * 100)}%)")
                break
    checks.append(
        {
            "rule_id": "DUP-1",
            "passed": len(dup_hits) == 0,
            "severity": "medium" if dup_hits else "ok",
            "message": "与近期发帖无重复撞车" if not dup_hits else "; ".join(dup_hits),
        }
    )
    medium_reasons.extend(dup_hits)

    # --- HOT-1: Hot Topic Safety & Expiry ---
    hot_errors: list[str] = []
    if hot_topic is not None:
        if hot_topic.safety_level == "blocked" or hot_topic.status == "blocked":
            hot_errors.append("关联热点已命中安全禁区被封禁")
        elif hot_topic.status == "expired":
            hot_errors.append("关联热点已过期")
        else:
            medium_reasons.append(f"关联实时热点「{hot_topic.title}」，按策略需人工确认")
    checks.append(
        {
            "rule_id": "HOT-1",
            "passed": len(hot_errors) == 0,
            "severity": "high" if hot_errors else "ok",
            "message": "热点安全校验通过" if not hot_errors else "; ".join(hot_errors),
        }
    )
    hard_blockers.extend(hot_errors)

    if hard_blockers:
        risk_level = "high"
    elif medium_reasons:
        risk_level = "medium"
    else:
        risk_level = "low"

    return {
        "passed": len(hard_blockers) == 0,
        "risk_level": risk_level,
        "risk_reasons": hard_blockers + medium_reasons,
        "matched_facts": matched_facts,
        "checks": checks,
    }
