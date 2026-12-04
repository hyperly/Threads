from __future__ import annotations

import re
from datetime import datetime, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.account import Account, Persona
from app.models.memory_engage import PostMemory
from app.schemas.memory_engage import ContradictionCheckResponse, MemoryContradictionItem
from app.services.threads_publisher import fetch_threads_recent_posts

# Deterministic fact patterns for MEM-2 & MEM-4
_RELATIONSHIP_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "single",
        re.compile(
            r"\b(i'?m single|been single|still single|as a single|single for|单身|目前单身|一直单身)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "has_boyfriend",
        re.compile(
            r"\b(my boyfriend|my bf\b|with my boyfriend|我男朋友|我男友)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "has_girlfriend",
        re.compile(
            r"\b(my girlfriend|my gf\b|with my girlfriend|我女朋友|我女友)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "married",
        re.compile(
            r"\b(my husband|my wife|i'?m married|we'?re married|我老公|我老婆|已婚)\b",
            re.IGNORECASE,
        ),
    ),
]

_WORK_MODE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "wfh",
        re.compile(
            r"\b(work from home|working from home|wfh|remote job|work remotely|在家办公|居家办公|远程办公)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "in_office",
        re.compile(
            r"\b(go to the office|in the office|commute to the office|office every day|去办公室上班|每天通勤去公司|坐班)\b",
            re.IGNORECASE,
        ),
    ),
]

_CITY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("new_york", re.compile(r"\b(in nyc|live in nyc|live in new york|in brooklyn|in manhattan|住在纽约)\b", re.IGNORECASE)),
    ("los_angeles", re.compile(r"\b(in la\b|live in la\b|live in los angeles|in santa monica|住在洛杉矶)\b", re.IGNORECASE)),
    ("chicago", re.compile(r"\b(in chicago|live in chicago|住在芝加哥)\b", re.IGNORECASE)),
    ("seattle", re.compile(r"\b(in seattle|live in seattle|住在西雅图)\b", re.IGNORECASE)),
    ("austin", re.compile(r"\b(in austin|live in austin|住在奥斯汀)\b", re.IGNORECASE)),
]

_RECURRING_PEOPLE_RE = re.compile(
    r"\b(movie guy|coffee guy|gym guy|bestie|roommate|sister|brother|best friend)\b",
    re.IGNORECASE,
)

_CONFLICTING_RELATIONSHIPS: set[tuple[str, str]] = {
    ("single", "has_boyfriend"),
    ("single", "has_girlfriend"),
    ("single", "married"),
    ("has_boyfriend", "single"),
    ("has_girlfriend", "single"),
    ("married", "single"),
}

_CONFLICTING_WORK_MODES: set[tuple[str, str]] = {
    ("wfh", "in_office"),
    ("in_office", "wfh"),
}


def extract_facts_from_text(text: str) -> dict:
    """MEM-2: Deterministically extract structured persona facts from post or reply text."""

    facts: dict = {}
    for label, pat in _RELATIONSHIP_PATTERNS:
        if pat.search(text):
            facts["relationship_status"] = label
            break

    for label, pat in _WORK_MODE_PATTERNS:
        if pat.search(text):
            facts["work_mode"] = label
            break

    for label, pat in _CITY_PATTERNS:
        if pat.search(text):
            facts["city"] = label
            break

    people = sorted({m.group(1).lower() for m in _RECURRING_PEOPLE_RE.finditer(text)})
    if people:
        facts["people"] = people

    return facts


def _extract_opening_line(text: str) -> str:
    stripped = text.strip()
    if not stripped:
        return ""
    first_line = stripped.splitlines()[0].strip()
    return first_line[:240]


def extract_storyline_tag(text: str, facts: dict) -> str | None:
    """MEM-6: Automatically infer a storyline_tag from recurring characters or dating milestones."""

    people = facts.get("people") or []
    for person in people:
        slug = re.sub(r"[^a-z0-9]+", "-", str(person).lower()).strip("-")
        if slug:
            return f"storyline:{slug}"
    lowered = text.lower()
    if re.search(r"\b(first date|second date|third date|fourth date)\b", lowered):
        return "storyline:dating-progression"
    if re.match(r"^\s*update\b", lowered):
        return "storyline:update-followup"
    return None


def record_post_memory(
    db: Session,
    *,
    account_id: str,
    body: str,
    persona_id: str | None = None,
    publish_task_id: str | None = None,
    threads_post_id: str | None = None,
    source_type: str = "PUBLISHED_POST",
    storyline_tag: str | None = None,
    insertion_phrase: str | None = None,
    commit: bool = True,
) -> PostMemory:
    """MEM-2 & MEM-6: Store a post/reply into account PostMemory with extracted facts and storyline_tag."""

    facts = extract_facts_from_text(body)
    resolved_storyline = storyline_tag or extract_storyline_tag(body, facts)
    mem = PostMemory(
        account_id=account_id,
        persona_id=persona_id,
        publish_task_id=publish_task_id,
        threads_post_id=threads_post_id,
        source_type=source_type,
        body=body,
        extracted_facts=facts,
        storyline_tag=resolved_storyline,
        opening_line=_extract_opening_line(body),
        insertion_phrase=insertion_phrase,
    )
    db.add(mem)
    if commit:
        db.commit()
        db.refresh(mem)
    else:
        db.flush()
    return mem


def import_account_history(
    db: Session,
    account_id: str,
    *,
    limit: int = 10,
    dry_run: bool | None = None,
    http_client: httpx.Client | None = None,
) -> list[PostMemory]:
    """MEM-1: Import historical posts from Threads Official API (or dry-run samples) into PostMemory."""

    account = db.get(Account, account_id)
    if account is None:
        raise KeyError(f"Account '{account_id}' not found")

    use_dry_run = settings.threads_publish_dry_run if dry_run is None else dry_run
    persona = db.scalar(select(Persona).where(Persona.account_id == account.id))

    if use_dry_run:
        raw_posts = [
            {
                "id": f"hist_{account.handle}_01",
                "text": "i'm single and honestly working from home in nyc has made my coffee shop routine way too predictable.",
            },
            {
                "id": f"hist_{account.handle}_02",
                "text": "my roommate said i need to stop rating dates by whether they remember my iced matcha order.",
            },
        ]
    else:
        if not account.oauth_access_token:
            raise ValueError(f"账号 @{account.handle} 缺少 OAuth Token，无法拉取历史帖子")
        raw_posts = fetch_threads_recent_posts(
            account.oauth_access_token, limit=limit, http_client=http_client
        )

    existing_post_ids = set(
        db.scalars(
            select(PostMemory.threads_post_id).where(
                PostMemory.account_id == account.id,
                PostMemory.threads_post_id.is_not(None),
            )
        ).all()
    )

    imported: list[PostMemory] = []
    for item in raw_posts:
        pid = str(item.get("id") or "").strip()
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        if pid and pid in existing_post_ids:
            continue
        mem = record_post_memory(
            db,
            account_id=account.id,
            persona_id=persona.id if persona else None,
            threads_post_id=pid or None,
            source_type="IMPORTED_HISTORY",
            body=text,
            commit=False,
        )
        if pid:
            existing_post_ids.add(pid)
        imported.append(mem)

    db.commit()
    for m in imported:
        db.refresh(m)
    return imported


def detect_memory_contradictions(
    db: Session,
    account_id: str,
    draft_body: str,
) -> ContradictionCheckResponse:
    """MEM-4 & MEM-5: Check draft facts against all historical PostMemory (including deleted posts)."""

    draft_facts = extract_facts_from_text(draft_body)
    if not draft_facts:
        return ContradictionCheckResponse(
            account_id=account_id,
            has_contradiction=False,
            extracted_draft_facts={},
            conflicts=[],
        )

    memories = list(
        db.scalars(
            select(PostMemory)
            .where(PostMemory.account_id == account_id)
            .order_by(PostMemory.created_at.desc())
        ).all()
    )

    conflicts: list[MemoryContradictionItem] = []
    seen_keys: set[tuple[str, str]] = set()

    for mem in memories:
        prev_facts = mem.extracted_facts or {}
        # 1. Relationship status contradiction
        prev_rel = prev_facts.get("relationship_status")
        draft_rel = draft_facts.get("relationship_status")
        if prev_rel and draft_rel and (prev_rel, draft_rel) in _CONFLICTING_RELATIONSHIPS:
            key = ("relationship_status", mem.id)
            if key not in seen_keys:
                seen_keys.add(key)
                conflicts.append(
                    MemoryContradictionItem(
                        memory_id=mem.id,
                        threads_post_id=mem.threads_post_id,
                        conflict_field="relationship_status",
                        previous_fact=str(prev_rel),
                        draft_fact=str(draft_rel),
                        source_excerpt=mem.body[:140],
                        is_deleted_post=bool(mem.is_deleted),
                    )
                )

        # 2. Work mode contradiction (WFH vs in_office)
        prev_work = prev_facts.get("work_mode")
        draft_work = draft_facts.get("work_mode")
        if prev_work and draft_work and (prev_work, draft_work) in _CONFLICTING_WORK_MODES:
            key = ("work_mode", mem.id)
            if key not in seen_keys:
                seen_keys.add(key)
                conflicts.append(
                    MemoryContradictionItem(
                        memory_id=mem.id,
                        threads_post_id=mem.threads_post_id,
                        conflict_field="work_mode",
                        previous_fact=str(prev_work),
                        draft_fact=str(draft_work),
                        source_excerpt=mem.body[:140],
                        is_deleted_post=bool(mem.is_deleted),
                    )
                )

        # 3. City contradiction
        prev_city = prev_facts.get("city")
        draft_city = draft_facts.get("city")
        if prev_city and draft_city and prev_city != draft_city:
            key = ("city", mem.id)
            if key not in seen_keys:
                seen_keys.add(key)
                conflicts.append(
                    MemoryContradictionItem(
                        memory_id=mem.id,
                        threads_post_id=mem.threads_post_id,
                        conflict_field="city",
                        previous_fact=str(prev_city),
                        draft_fact=str(draft_city),
                        source_excerpt=mem.body[:140],
                        is_deleted_post=bool(mem.is_deleted),
                    )
                )

    return ContradictionCheckResponse(
        account_id=account_id,
        has_contradiction=len(conflicts) > 0,
        extracted_draft_facts=draft_facts,
        conflicts=conflicts,
    )


def mark_memory_deleted(db: Session, memory_id: str, reason: str = "人工标记删除") -> PostMemory:
    """MEM-5: Soft-delete a memory entry (still participates in MEM-4 contradiction detection)."""

    mem = db.get(PostMemory, memory_id)
    if mem is None:
        raise KeyError(f"PostMemory '{memory_id}' not found")
    mem.is_deleted = True
    mem.deleted_reason = reason
    mem.deleted_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(mem)
    return mem
