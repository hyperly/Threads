from __future__ import annotations

import math
import random
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.models.account import Persona
from app.models.brand import Brand
from app.models.candidate import Candidate
from app.models.case import CaseElement, InsertionLanguageSample, ReferenceCase
from app.models.memory_engage import PostMemory
from app.schemas.generation import (
    EmbedCarrier,
    GenerationPlan,
    GenerationPlanRequest,
    GenreType,
    PlannedElement,
    PostType,
)

# PRD-v3 §5.1 首期题材与案例形式/用途范围映射
GENRE_ALLOWED_FORMS: dict[GenreType, set[str]] = {
    "short-story": {"短故事", "对话体短故事"},
    "chat-log": {"短文 + 聊天截图", "短文+聊天截图"},
    "profile-card": {"截图（资料卡）", "截图(资料卡)"},
    "ask": {"提问"},
}

GENRE_ALLOWED_SCOPES: dict[GenreType, set[str]] = {
    "short-story": {"主体", "结构"},
    "chat-log": {"主体"},
    "profile-card": {"主体"},
    "ask": {"互动"},
}

SKELETON_COOLDOWN_DAYS = 7  # CL-20: 同一主体案例 7 天内最多做 1 次骨架
ELEMENT_DECAY_DAYS = 14  # CL-20: 同一元素 14 天内用过 2 次以上降权
ELEMENT_DECAY_USE_THRESHOLD = 2
ELEMENT_DECAY_WEIGHT = 0.3


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _persona_allows_case(persona: Persona, case: ReferenceCase) -> bool:
    skeletons_cfg = persona.allowed_skeletons
    if not skeletons_cfg:
        return True
    if isinstance(skeletons_cfg, list):
        return case.case_id in skeletons_cfg
    if isinstance(skeletons_cfg, dict):
        mode = skeletons_cfg.get("mode", "all_except")
        excluded = set(skeletons_cfg.get("excluded_case_ids", []))
        included = set(skeletons_cfg.get("included_case_ids", []))
        allowed_valences = skeletons_cfg.get("allowed_valences")
        valence_map = {"positive": "正向", "neutral": "中性", "negative": "负向"}
        if allowed_valences:
            norm_valences = {valence_map.get(v, v) for v in allowed_valences}
            if case.valence not in norm_valences:
                return False
        if mode == "only":
            return case.case_id in included
        return case.case_id not in excluded
    return True


def compute_weekly_pr_cap(
    db: Session,
    *,
    weekly_total_posts: int,
    persona: Persona | None = None,
) -> tuple[int, int]:
    """P0-1: Configurable PR post cap driven directly by persona.pr_ratio_cap (default 0.20 = 1 PR per 5 posts)."""

    available_main_cases = db.scalar(
        select(func.count(ReferenceCase.case_id)).where(
            ReferenceCase.status == "ADMITTED",
            ReferenceCase.usage_scope == "主体",
            ReferenceCase.insertion.in_(["允许", "有条件"]),
        )
    ) or 0

    target_ratio = (
        float(persona.pr_ratio_cap)
        if (persona is not None and persona.pr_ratio_cap is not None)
        else 0.20
    )

    seven_days_ago = datetime.now(timezone.utc) - timedelta(days=7)
    pr_stmt = select(func.count(Candidate.id)).where(
        Candidate.post_type == "PR贴",
        Candidate.review_status != "REJECTED",
        Candidate.created_at >= seven_days_ago,
    )
    # Weekly PR usage is scoped per account (fallback to persona if unbound)
    if persona is not None:
        if persona.account_id:
            pr_stmt = pr_stmt.where(Candidate.account_id == persona.account_id)
        else:
            pr_stmt = pr_stmt.where(Candidate.persona_id == persona.id)
    weekly_pr_used = db.scalar(pr_stmt) or 0

    # Strict 0% boundary: never force 1 PR post when ratio is 0 or no insertable main cases exist
    if target_ratio <= 0.0 or available_main_cases <= 0:
        return 0, int(weekly_pr_used)

    ratio_cap = math.floor(weekly_total_posts * target_ratio)
    cap = min(available_main_cases, ratio_cap)

    return int(cap), int(weekly_pr_used)


def recommend_next_post_type(
    db: Session,
    *,
    account_id: str | None,
    persona: Persona | None = None,
) -> PostType:
    """P0-1 sliding window recommender: e.g. 20% -> 1 PR post per 5 posts (4 daily + 1 PR)."""

    from app.models.publish import PublishTask

    target_ratio = (
        float(persona.pr_ratio_cap)
        if (persona is not None and persona.pr_ratio_cap is not None)
        else 0.20
    )
    if target_ratio <= 0.0:
        return "日常贴"
    if target_ratio >= 1.0:
        return "PR贴"

    window_size = max(1, round(1.0 / target_ratio))
    recent_types: list[str] = []

    if account_id:
        tasks = list(
            db.scalars(
                select(PublishTask)
                .where(
                    PublishTask.account_id == account_id,
                    PublishTask.status.in_(["SCHEDULED", "PUBLISHED"]),
                )
                .order_by(PublishTask.scheduled_at.desc())
                .limit(window_size - 1)
            ).all()
        )
        for t in tasks:
            cand = db.get(Candidate, t.candidate_id) if t.candidate_id else None
            if cand is not None:
                recent_types.append(cand.post_type)

    pr_in_window = sum(1 for pt in recent_types if pt == "PR贴")
    projected_total = len(recent_types) + 1
    if (pr_in_window + 1) / max(window_size, projected_total) <= target_ratio + 1e-9 and pr_in_window == 0:
        return "PR贴"
    return "日常贴"


def compute_element_weight(element: CaseElement, now: datetime) -> float:
    """CL-20: 14 天内用过 2 次以上的元素赋予降权因子 W = 0.3."""

    last_used = _as_utc(element.last_used_at)
    if last_used is not None and (now - last_used) <= timedelta(days=ELEMENT_DECAY_DAYS):
        if element.use_count >= ELEMENT_DECAY_USE_THRESHOLD:
            return ELEMENT_DECAY_WEIGHT
    return 1.0


def _weighted_choice(rng: random.Random, items: list, weights: list[float]):
    total = sum(weights)
    if total <= 0:
        return rng.choice(items)
    return rng.choices(items, weights=weights, k=1)[0]


def _pick_skeleton_case(
    db: Session,
    persona: Persona,
    req: GenerationPlanRequest,
    now: datetime,
    rng: random.Random,
) -> ReferenceCase:
    allowed_forms = GENRE_ALLOWED_FORMS[req.genre]
    allowed_scopes = GENRE_ALLOWED_SCOPES[req.genre]

    cases = list(
        db.scalars(
            select(ReferenceCase)
            .options(selectinload(ReferenceCase.elements))
            .where(
                ReferenceCase.status == "ADMITTED",
                ReferenceCase.form.in_(allowed_forms),
                ReferenceCase.usage_scope.in_(allowed_scopes),
            )
            .order_by(ReferenceCase.case_id.asc())
        ).all()
    )

    # Filter by persona allowed_skeletons
    cases = [c for c in cases if _persona_allows_case(persona, c)]
    if not cases:
        raise ValueError(f"题材 '{req.genre}' 没有可用的已入库骨架案例（受人设与案例库库存限制）")

    # Hard usage cap: once a case has been used >= max_case_usage_count times, stop reusing it as skeleton
    max_uses = max(1, int(settings.max_case_usage_count))
    under_cap_cases = [c for c in cases if int(c.usage_count or 0) < max_uses]
    if not under_cap_cases:
        raise ValueError(
            f"题材 '{req.genre}' 的可用骨架案例均已达到最大使用次数上限（{max_uses} 次），请前往案例库归档并补充新案例"
        )
    cases = under_cap_cases

    # CL-20: 7 天内使用过的主体案例强制剔除冷却中案例
    cooldown_cutoff = now - timedelta(days=SKELETON_COOLDOWN_DAYS)
    cooled_cases = [
        c
        for c in cases
        if not (
            c.usage_scope == "主体"
            and _as_utc(c.last_used_at) is not None
            and _as_utc(c.last_used_at) >= cooldown_cutoff
        )
    ]
    if not cooled_cases:
        raise ValueError(f"题材 '{req.genre}' 的主体骨架案例均在 7 天冷却期内（CL-20）")

    # If user wants PR post, prefer human-confirmed insertable main skeletons (PRD-v5.1 CASE-4)
    if req.want_pr:
        pr_candidates = [
            c
            for c in cooled_cases
            if c.insertion in {"允许", "有条件"} and c.human_confirmation in {"已确认", "已人工确认"}
        ]
        if not pr_candidates:
            pr_candidates = [
                c
                for c in cooled_cases
                if c.insertion in {"允许", "有条件"} and c.human_confirmation != "仅AI初评"
            ]
        if pr_candidates:
            cooled_cases = pr_candidates

    # Weight cases by average element weight (CL-20)
    case_weights: list[float] = []
    for c in cooled_cases:
        if c.elements:
            w = sum(compute_element_weight(e, now) for e in c.elements) / len(c.elements)
        else:
            w = 1.0
        case_weights.append(w)

    return _weighted_choice(rng, cooled_cases, case_weights)


def _select_primary_skeleton_elements(skeleton_case: ReferenceCase, now: datetime) -> list[PlannedElement]:
    """Select the core skeleton element(s) from the chosen skeleton case (GEN-1)."""

    evidence_level = str(skeleton_case.source.get("evidence_level", "仅首帖"))
    chosen: list[PlannedElement] = []

    # Priority: 故事结构 -> 视觉证据 -> 评论入口 (for ask)
    primary = next((e for e in skeleton_case.elements if e.role == "故事结构"), None)
    if primary is None:
        primary = next((e for e in skeleton_case.elements if e.role == "视觉证据"), None)
    if primary is None:
        primary = next((e for e in skeleton_case.elements if e.role == "评论入口"), None)
    if primary is None and skeleton_case.elements:
        primary = skeleton_case.elements[0]

    if primary is not None:
        chosen.append(
            PlannedElement(
                element_id=primary.element_id,
                case_id=skeleton_case.case_id,
                role=primary.role,
                slot="骨架",
                mechanism=primary.mechanism,
                pattern=primary.pattern,
                evidence=primary.evidence,
                evidence_level=evidence_level,
                weight=compute_element_weight(primary, now),
            )
        )

    # Optionally include 1 concrete detail or visual evidence from the SAME skeleton case
    detail = next(
        (
            e
            for e in skeleton_case.elements
            if e.element_id != (primary.element_id if primary else "")
            and e.role in {"具体细节", "视觉证据"}
        ),
        None,
    )
    if detail is not None:
        chosen.append(
            PlannedElement(
                element_id=detail.element_id,
                case_id=skeleton_case.case_id,
                role=detail.role,
                slot="骨架细节",
                mechanism=detail.mechanism,
                pattern=detail.pattern,
                evidence=detail.evidence,
                evidence_level=evidence_level,
                weight=compute_element_weight(detail, now),
            )
        )
    return chosen


def _pick_optional_aux_element(
    db: Session,
    *,
    exclude_case_ids: set[str],
    now: datetime,
    rng: random.Random,
) -> tuple[PlannedElement | None, list[str]]:
    """GEN-2: 最多从辅助池取一个语言节奏元素，且来自不同案例（GEN-4）."""

    rows = list(
        db.scalars(
            select(CaseElement)
            .join(ReferenceCase, CaseElement.case_id == ReferenceCase.case_id)
            .options(selectinload(CaseElement.reference_case))
            .where(
                ReferenceCase.status == "ADMITTED",
                ReferenceCase.usage_scope == "辅助",
                ReferenceCase.usage_count < max(1, int(settings.max_case_usage_count)),
                CaseElement.role == "语言节奏",
                ReferenceCase.case_id.notin_(exclude_case_ids),
            )
            .order_by(CaseElement.element_id.asc())
        ).all()
    )
    if not rows:
        return None, []
    weights = [compute_element_weight(e, now) for e in rows]
    picked = _weighted_choice(rng, rows, weights)
    case_obj = picked.reference_case
    return (
        PlannedElement(
            element_id=picked.element_id,
            case_id=picked.case_id,
            role=picked.role,
            slot="辅助",
            mechanism=picked.mechanism,
            pattern=picked.pattern,
            evidence=picked.evidence,
            evidence_level=str(case_obj.source.get("evidence_level", "仅首帖")),
            weight=compute_element_weight(picked, now),
        ),
        list(case_obj.constraints or []),
    )


def _pick_optional_comment_entry(
    db: Session,
    *,
    exclude_case_ids: set[str],
    now: datetime,
    rng: random.Random,
) -> tuple[PlannedElement | None, list[str]]:
    """GEN-3: 最多取一个评论入口元素放在结尾，且来自不同案例（GEN-4）."""

    rows = list(
        db.scalars(
            select(CaseElement)
            .join(ReferenceCase, CaseElement.case_id == ReferenceCase.case_id)
            .options(selectinload(CaseElement.reference_case))
            .where(
                ReferenceCase.status == "ADMITTED",
                ReferenceCase.usage_count < max(1, int(settings.max_case_usage_count)),
                CaseElement.role == "评论入口",
                ReferenceCase.case_id.notin_(exclude_case_ids),
            )
            .order_by(CaseElement.element_id.asc())
        ).all()
    )
    if not rows:
        return None, []
    weights = [compute_element_weight(e, now) for e in rows]
    picked = _weighted_choice(rng, rows, weights)
    case_obj = picked.reference_case
    return (
        PlannedElement(
            element_id=picked.element_id,
            case_id=picked.case_id,
            role=picked.role,
            slot="评论入口",
            mechanism=picked.mechanism,
            pattern=picked.pattern,
            evidence=picked.evidence,
            evidence_level=str(case_obj.source.get("evidence_level", "仅首帖")),
            weight=compute_element_weight(picked, now),
        ),
        list(case_obj.constraints or []),
    )


def _resolve_fit_point(brand: Brand, req: GenerationPlanRequest) -> tuple[str | None, str | None]:
    if req.fit_point and req.fit_point.strip():
        category = brand.brand_messages[0]["category"] if brand.brand_messages else "兴趣爱好契合"
        return req.fit_point.strip(), category
    return None, None


def build_generation_plan(
    db: Session,
    req: GenerationPlanRequest,
    *,
    now: datetime | None = None,
) -> GenerationPlan:
    """PRD-v3 §5.2–5.6: Build a deterministic, constraint-aware GenerationPlan."""

    now = now or datetime.now(timezone.utc)
    rng = random.Random(req.seed)

    brand = db.get(Brand, req.brand_id)
    if brand is None:
        raise ValueError(f"Brand '{req.brand_id}' 不存在")

    persona = db.scalar(select(Persona).where(Persona.persona_key == req.persona_key))
    if persona is None:
        raise ValueError(f"Persona '{req.persona_key}' 不存在")

    if persona.allowed_genres and req.genre not in persona.allowed_genres and req.genre != "profile-card":
        # Note: Maya's example config lists short-story/chat-log/ask; warn or reject strictly?
        # Keep strict enforcement only when persona explicitly restricts allowed_genres.
        raise ValueError(f"Persona '{req.persona_key}' 不允许生成题材 '{req.genre}'（允许: {persona.allowed_genres}）")

    weekly_pr_cap, weekly_pr_used = compute_weekly_pr_cap(
        db, weekly_total_posts=req.weekly_total_posts, persona=persona
    )
    skeleton_case = _pick_skeleton_case(db, persona, req, now, rng)

    # 植入决策树 (PRD-v3 §5.3)
    post_type: PostType = "日常贴"
    embed_carrier: EmbedCarrier = "无"
    downgrade_reason: str | None = None
    fit_point, fit_category = _resolve_fit_point(brand, req)

    if req.want_pr:
        if skeleton_case.insertion == "禁止":
            downgrade_reason = f"骨架案例 {skeleton_case.case_id} 植入许可为「禁止」，自动降级为日常贴"
        elif weekly_pr_used >= weekly_pr_cap:
            downgrade_reason = f"本周 PR 贴已达库存上限 ({weekly_pr_used}/{weekly_pr_cap})，自动降级为日常贴"
        elif not fit_point:
            downgrade_reason = "故事缺少具体契合点 (fit_point)，按自然度优先原则降级为日常贴 (GEN-9)"
        else:
            post_type = "PR贴"
            carrier_val = skeleton_case.carrier if skeleton_case.carrier in {"文字", "界面"} else "文字"
            embed_carrier = carrier_val  # type: ignore[assignment]
            if skeleton_case.insertion == "有条件" and skeleton_case.insertion_note:
                pass  # 条件注入 inherited_constraints

    elements = _select_primary_skeleton_elements(skeleton_case, now)
    used_case_ids = {skeleton_case.case_id}
    inherited_constraints: list[str] = list(skeleton_case.constraints or [])

    if skeleton_case.insertion == "有条件" and skeleton_case.insertion_note and post_type == "PR贴":
        if skeleton_case.insertion_note not in inherited_constraints:
            inherited_constraints.append(f"有条件植入要求：{skeleton_case.insertion_note}")

    # GEN-2: short-story 可选配 1 句辅助元素
    if req.genre == "short-story":
        aux_elem, aux_constraints = _pick_optional_aux_element(db, exclude_case_ids=used_case_ids, now=now, rng=rng)
        if aux_elem is not None:
            elements.append(aux_elem)
            used_case_ids.add(aux_elem.case_id)
            inherited_constraints.extend(aux_constraints)

    # GEN-3: chat-log / short-story 可选配 1 个评论入口（ask 本身骨架就是评论入口）
    if req.genre in {"short-story", "chat-log"}:
        comment_elem, comment_constraints = _pick_optional_comment_entry(
            db, exclude_case_ids=used_case_ids, now=now, rng=rng
        )
        if comment_elem is not None:
            elements.append(comment_elem)
            used_case_ids.add(comment_elem.case_id)
            inherited_constraints.extend(comment_constraints)

    # Deduplicate inherited_constraints preserving order
    dedup_constraints = list(dict.fromkeys(c for c in inherited_constraints if c and c.strip()))

    # Skill INSERTION LANGUAGE LIBRARY: pick least-used insertion sample for PR posts
    insertion_sample: dict | None = None
    if post_type == "PR贴":
        samples = list(
            db.scalars(
                select(InsertionLanguageSample).order_by(
                    InsertionLanguageSample.use_count.asc(),
                    InsertionLanguageSample.last_used_at.asc().nullsfirst(),
                    InsertionLanguageSample.sample_id.asc(),
                )
            ).all()
        )
        if samples:
            # Prefer team templates / matching carrier, rotating among least-used pool
            pool = samples[: max(3, min(6, len(samples)))]
            chosen_sample = rng.choice(pool)
            insertion_sample = {
                "sample_id": chosen_sample.sample_id,
                "brand_source": chosen_sample.brand_source,
                "is_team_template": chosen_sample.is_team_template,
                "excerpt": chosen_sample.excerpt,
                "mention_pattern": chosen_sample.mention_pattern,
                "mention_position": chosen_sample.mention_position,
                "tone": chosen_sample.tone,
                "reusable_rule": chosen_sample.reusable_rule,
                "avoid": chosen_sample.avoid,
            }

    # Skill MEM-3: fetch recent non-deleted PostMemory excerpts & extracted facts for this account
    memory_context: list[str] = []
    if persona.account_id:
        mems = list(
            db.scalars(
                select(PostMemory)
                .where(
                    PostMemory.account_id == persona.account_id,
                    PostMemory.is_deleted.is_(False),
                )
                .order_by(PostMemory.created_at.desc())
                .limit(5)
            ).all()
        )
        for m in mems:
            fact_str = f" | facts={m.extracted_facts}" if m.extracted_facts else ""
            memory_context.append(f"[{m.source_type}] {m.body[:120]}{fact_str}")

    cross_mechanisms = list((skeleton_case.assessment or {}).get("cross_mechanisms") or [])

    # GEN-10: profile-card 资料卡内容一律虚构，标 is_concept=True
    is_concept = req.genre == "profile-card"

    return GenerationPlan(
        plan_id=f"plan-{uuid.uuid4().hex[:10]}",
        brand_id=brand.brand_id,
        persona_id=persona.id,
        persona_key=persona.persona_key,
        account_id=persona.account_id,
        genre=req.genre,
        topic=req.topic.strip(),
        skeleton_case_id=skeleton_case.case_id,
        skeleton_usage_scope=skeleton_case.usage_scope,
        skeleton_valence=skeleton_case.valence,
        skeleton_insertion=skeleton_case.insertion,
        post_type=post_type,
        embed_carrier=embed_carrier,
        fit_point=fit_point if post_type == "PR贴" else None,
        fit_point_category=fit_category if post_type == "PR贴" else None,
        downgrade_reason=downgrade_reason,
        is_concept=is_concept,
        has_prior_context=req.has_prior_context,
        weekly_pr_cap=weekly_pr_cap,
        weekly_pr_used=weekly_pr_used,
        elements=elements,
        inherited_constraints=dedup_constraints,
        insertion_sample=insertion_sample,
        cross_mechanisms=cross_mechanisms,
        memory_context=memory_context,
    )
