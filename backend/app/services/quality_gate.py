from __future__ import annotations

import json
import re
from typing import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account import Persona
from app.models.brand import Brand
from app.models.case import ReferenceCase
from app.schemas.generation import GateCheckDetail, GateReport, GeneratedDraft, GenerationPlan
from app.services.llm_provider import LLMProvider

URL_REGEX = re.compile(r"https?://\S+", re.IGNORECASE)
WORD_REGEX = re.compile(r"[a-z0-9']+")

# QG-2: Common everyday 5-gram whitelist
NGRAM_WHITELIST: set[tuple[str, ...]] = {
    ("on", "our", "first", "date", "and"),
    ("went", "on", "a", "first", "date"),
    ("the", "rest", "of", "the", "night"),
    ("for", "the", "first", "time", "in"),
}

# QG-3: Gender generalization patterns
GENDER_GENERALIZATION_PATTERNS = (
    re.compile(r"\ball men\b", re.IGNORECASE),
    re.compile(r"\ball women\b", re.IGNORECASE),
    re.compile(r"\bmen always\b", re.IGNORECASE),
    re.compile(r"\bwomen always\b", re.IGNORECASE),
)

# QG-6: Evidence extrapolation phrases
EXTRAPOLATION_PHRASES = (
    "everyone says",
    "everyone in the comments",
    "the comments are saying",
    "people in the comments",
    "everyone knows that",
    "大家都说",
    "评论区都在说",
    "所有人都说",
)

# L3: High-risk AI flavor words/phrases
AI_FLAVOR_PHRASES: dict[str, float] = {
    "delve": 0.35,
    "delve into": 0.45,
    "testament": 0.35,
    "testament to": 0.45,
    "in a world where": 0.45,
    "landscape": 0.30,
    "game-changer": 0.35,
    "tapestry": 0.40,
    "seamlessly": 0.30,
    "foster": 0.25,
    "elevate": 0.25,
    "it's not just about": 0.45,
    "realm of": 0.35,
    "embark on": 0.35,
}

L3_AI_FLAVOR_THRESHOLD = 0.4
MAX_L3_REWRITE_ATTEMPTS = 2


def _extract_words(text: str) -> list[str]:
    return WORD_REGEX.findall(text.lower())


def _extract_ngrams(words: list[str], n: int = 5) -> set[tuple[str, ...]]:
    if len(words) < n:
        return set()
    return {tuple(words[i : i + n]) for i in range(len(words) - n + 1)}


def _flatten_asset_text(payload: dict | None) -> str:
    if not payload:
        return ""
    return json.dumps(payload, ensure_ascii=False)


def _first_sentence(text: str) -> str:
    stripped = text.strip()
    if not stripped:
        return ""
    first_line = stripped.splitlines()[0]
    parts = re.split(r"[.!?。！？]", first_line, maxsplit=1)
    return parts[0].strip()


def detect_ai_flavor(text: str) -> tuple[float, list[str]]:
    lowered = text.lower()
    flagged: list[str] = []
    score = 0.0
    for phrase, weight in AI_FLAVOR_PHRASES.items():
        if re.search(rf"\b{re.escape(phrase)}\b", lowered):
            flagged.append(phrase)
            score += weight
    return min(1.0, round(score, 3)), flagged


def _run_l1_schema(draft: GeneratedDraft, plan: GenerationPlan) -> list[GateCheckDetail]:
    checks: list[GateCheckDetail] = []

    body_len = len(draft.body.strip())
    checks.append(
        GateCheckDetail(
            rule_id="L1-LEN",
            layer="L1",
            passed=0 < body_len <= 500,
            message=f"正文长度 {body_len} 字符（要求 1..500）",
        )
    )

    urls = URL_REGEX.findall(draft.body)
    checks.append(
        GateCheckDetail(
            rule_id="L1-URLS",
            layer="L1",
            passed=len(urls) <= 5,
            message=f"外链数量 {len(urls)}（上限 5）",
        )
    )

    angles_ok = len(draft.comment_angles) >= 3
    checks.append(
        GateCheckDetail(
            rule_id="L1-ANGLES",
            layer="L1",
            passed=angles_ok,
            message=f"评论切入角数量 {len(draft.comment_angles)}（要求 ≥ 3）",
        )
    )

    if plan.genre in {"chat-log", "profile-card"}:
        has_asset = bool(draft.asset_payload)
        checks.append(
            GateCheckDetail(
                rule_id="L1-ASSET",
                layer="L1",
                passed=has_asset,
                message="渲染图资产 payload 齐全" if has_asset else f"题材 {plan.genre} 缺少 asset_payload",
            )
        )

    return checks


def _run_l2_rules(
    draft: GeneratedDraft,
    plan: GenerationPlan,
    brand: Brand,
    referenced_cases: dict[str, ReferenceCase],
) -> list[GateCheckDetail]:
    checks: list[GateCheckDetail] = []
    body = draft.body
    asset_text = _flatten_asset_text(draft.asset_payload)
    combined_text = f"{body}\n{asset_text}"

    # QG-1: 用途越界
    qg1_errors: list[str] = []
    skeleton_case = referenced_cases.get(plan.skeleton_case_id)
    if skeleton_case is not None:
        if skeleton_case.usage_scope == "辅助":
            qg1_errors.append(f"辅助案例 {skeleton_case.case_id} 不得作为骨架")
        if skeleton_case.valence == "负向" and plan.post_type == "PR贴":
            qg1_errors.append(f"负向结构案例 {skeleton_case.case_id} 禁止生成 PR 贴")
    for ref in draft.references:
        if ref.role == "评论入口" and ref.slot not in {"评论入口", "骨架"}:
            qg1_errors.append(f"评论入口元素 {ref.element_id} 用在了非结尾/非提问槽位 '{ref.slot}'")
        if ref.case_id and ref.case_id in referenced_cases:
            c = referenced_cases[ref.case_id]
            if c.usage_scope == "辅助" and ref.slot == "骨架":
                qg1_errors.append(f"辅助案例元素 {ref.element_id} 被当成骨架")
    checks.append(
        GateCheckDetail(
            rule_id="QG-1",
            layer="L2",
            passed=len(qg1_errors) == 0,
            message="用途范围与槽位合规" if not qg1_errors else "; ".join(qg1_errors),
        )
    )

    # QG-2: 5-gram 照搬检测
    draft_ngrams = _extract_ngrams(_extract_words(combined_text), n=5) - NGRAM_WHITELIST
    copied_hits: list[str] = []
    for cid, ref_case in referenced_cases.items():
        first_post = str((ref_case.source or {}).get("first_post", ""))
        src_ngrams = _extract_ngrams(_extract_words(first_post), n=5) - NGRAM_WHITELIST
        overlap = draft_ngrams & src_ngrams
        if overlap:
            sample = " ".join(next(iter(overlap)))
            copied_hits.append(f"与 {cid} 命中 5-gram: '{sample}'")
    checks.append(
        GateCheckDetail(
            rule_id="QG-2",
            layer="L2",
            passed=len(copied_hits) == 0,
            message="5-gram 照搬检测通过" if not copied_hits else "; ".join(copied_hits),
        )
    )

    # QG-3: 继承约束机检（竞品词、Update 开头、性别泛化、首句禁品牌名、界面植入正文禁品牌名）
    qg3_errors: list[str] = []
    for comp in brand.forbidden_competitors or []:
        if comp and re.search(rf"\b{re.escape(comp)}\b", combined_text, re.IGNORECASE):
            qg3_errors.append(f"命中竞品禁用词 '{comp}'")

    if not plan.has_prior_context and re.match(r"^\s*update\b", body, re.IGNORECASE):
        qg3_errors.append("账号未发过前情，禁止以 'Update' 开头")

    for pat in GENDER_GENERALIZATION_PATTERNS:
        m = pat.search(body)
        if m:
            qg3_errors.append(f"命中性别泛化表达 '{m.group(0)}'")

    if brand.name:
        brand_pat = re.compile(rf"\b{re.escape(brand.name)}\b", re.IGNORECASE)
        if brand_pat.search(_first_sentence(body)):
            qg3_errors.append(f"首句禁止出现品牌名 '{brand.name}' (GEN-7)")
        if plan.post_type == "PR贴" and plan.embed_carrier == "界面" and brand_pat.search(body):
            qg3_errors.append(f"界面植入时正文不得提及品牌名 '{brand.name}'")

    checks.append(
        GateCheckDetail(
            rule_id="QG-3",
            layer="L2",
            passed=len(qg3_errors) == 0,
            message="继承约束与品牌硬规则通过" if not qg3_errors else "; ".join(qg3_errors),
        )
    )

    # QG-4: PR 贴必有契合点，且在正文或渲染图中找到对应词
    qg4_ok = True
    qg4_msg = "非 PR 贴，跳过契合点强校验"
    if plan.post_type == "PR贴":
        fp = (draft.fit_point or plan.fit_point or "").strip()
        if not fp:
            qg4_ok = False
            qg4_msg = "PR 贴缺少 fit_point"
        elif fp.lower() not in combined_text.lower():
            qg4_ok = False
            qg4_msg = f"PR 贴契合点 '{fp}' 未出现在正文或渲染图 payload 中"
        else:
            qg4_msg = f"PR 贴契合点 '{fp}' 已落点"
    checks.append(GateCheckDetail(rule_id="QG-4", layer="L2", passed=qg4_ok, message=qg4_msg))

    # QG-6: 证据外推拦截
    extrap_hits = [p for p in EXTRAPOLATION_PHRASES if p.lower() in combined_text.lower()]
    checks.append(
        GateCheckDetail(
            rule_id="QG-6",
            layer="L2",
            passed=len(extrap_hits) == 0,
            message="无证据外推词" if not extrap_hits else f"命中证据外推词: {', '.join(extrap_hits)}",
        )
    )

    return checks


def _load_referenced_cases(db: Session, case_ids: Iterable[str]) -> dict[str, ReferenceCase]:
    ids = list({cid for cid in case_ids if cid})
    if not ids:
        return {}
    rows = db.scalars(select(ReferenceCase).where(ReferenceCase.case_id.in_(ids))).all()
    return {r.case_id: r for r in rows}


def run_quality_gate_pipeline(
    db: Session,
    draft: GeneratedDraft,
    plan: GenerationPlan,
    brand: Brand,
    persona: Persona,
    llm_provider: LLMProvider,
) -> tuple[GeneratedDraft, GateReport]:
    """Execute L1 -> L2 -> L3 (with auto-rewrite) -> L4 (QG-5 grounding) pipeline."""

    all_case_ids = {plan.skeleton_case_id} | {e.case_id for e in plan.elements} | {
        r.case_id for r in draft.references if r.case_id
    }
    referenced_cases = _load_referenced_cases(db, all_case_ids)

    checks: list[GateCheckDetail] = []
    warnings: list[str] = []

    # L1 Schema
    l1_checks = _run_l1_schema(draft, plan)
    checks.extend(l1_checks)
    if any(not c.passed for c in l1_checks):
        return draft, GateReport(passed=False, blocked_layer="L1", checks=checks)

    # L2 Deterministic Rules
    l2_checks = _run_l2_rules(draft, plan, brand, referenced_cases)
    checks.extend(l2_checks)
    if any(not c.passed for c in l2_checks):
        return draft, GateReport(passed=False, blocked_layer="L2", checks=checks)

    # L3 AI Flavor Detection + Auto-Rewrite Loop
    ai_score, flagged = detect_ai_flavor(draft.body)
    rewrite_attempts = 0
    while ai_score > L3_AI_FLAVOR_THRESHOLD and rewrite_attempts < MAX_L3_REWRITE_ATTEMPTS:
        rewrite_attempts += 1
        draft = llm_provider.rewrite_reduce_ai_flavor(draft, plan, brand, persona, flagged)
        # Re-verify L1 & L2 after rewrite to ensure skeleton/fit_point/constraints were not broken
        re_l1 = _run_l1_schema(draft, plan)
        re_l2 = _run_l2_rules(draft, plan, brand, referenced_cases)
        if any(not c.passed for c in re_l1):
            checks.extend(re_l1)
            return draft, GateReport(
                passed=False,
                blocked_layer="L1",
                ai_flavor_score=ai_score,
                rewrite_attempts=rewrite_attempts,
                checks=checks,
            )
        if any(not c.passed for c in re_l2):
            checks.extend(re_l2)
            return draft, GateReport(
                passed=False,
                blocked_layer="L2",
                ai_flavor_score=ai_score,
                rewrite_attempts=rewrite_attempts,
                checks=checks,
            )
        ai_score, flagged = detect_ai_flavor(draft.body)

    l3_passed = ai_score <= L3_AI_FLAVOR_THRESHOLD
    checks.append(
        GateCheckDetail(
            rule_id="L3-AI-FLAVOR",
            layer="L3",
            passed=l3_passed,
            message=f"AI 味得分 {ai_score:.2f}（阈值 {L3_AI_FLAVOR_THRESHOLD}，改写 {rewrite_attempts} 次）"
            + (f"；命中: {', '.join(flagged)}" if flagged else ""),
        )
    )
    if not l3_passed:
        return draft, GateReport(
            passed=False,
            blocked_layer="L3",
            ai_flavor_score=ai_score,
            rewrite_attempts=rewrite_attempts,
            checks=checks,
        )

    # L4 Semantic Element Grounding (QG-5)
    grounding_map = llm_provider.verify_element_grounding(draft, plan)
    kept_refs = []
    removed_ids: list[str] = []
    for ref in draft.references:
        span = grounding_map.get(ref.element_id)
        if span:
            kept_refs.append(ref.model_copy(update={"grounded_span": span}))
        else:
            removed_ids.append(ref.element_id)
            warnings.append(f"QG-5: 元素 {ref.element_id} 在成稿中无明确落点，已自动从 references 移除")

    draft = draft.model_copy(update={"references": kept_refs})
    l4_ok = len(kept_refs) > 0
    checks.append(
        GateCheckDetail(
            rule_id="QG-5",
            layer="L4",
            passed=l4_ok,
            message=f"保留 {len(kept_refs)} 个已落点元素，移除 {len(removed_ids)} 个无落点元素",
        )
    )
    if not l4_ok:
        return draft, GateReport(
            passed=False,
            blocked_layer="L4",
            ai_flavor_score=ai_score,
            rewrite_attempts=rewrite_attempts,
            removed_ungrounded_elements=removed_ids,
            warnings=warnings,
            checks=checks,
        )

    return draft, GateReport(
        passed=True,
        blocked_layer=None,
        ai_flavor_score=ai_score,
        rewrite_attempts=rewrite_attempts,
        removed_ungrounded_elements=removed_ids,
        warnings=warnings,
        checks=checks,
    )
