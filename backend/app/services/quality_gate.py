from __future__ import annotations

import json
import re
from typing import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account import Persona
from app.models.brand import Brand
from app.models.case import ReferenceCase
from app.models.market import MarketPack
from app.schemas.generation import (
    AIFlavorBreakdownItem,
    GateCheckDetail,
    GateReport,
    GeneratedDraft,
    GenerationPlan,
)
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

# 2026-11-25 Duet 文稿边界: 禁止为强化植入私自编造未确认的测试题/匹配分数/推荐算法玩法
UNVERIFIED_PRODUCT_MECHANICS: tuple[str, ...] = (
    "match quiz",
    "dating quiz",
    "compatibility quiz",
    "compatibility score",
    "match score",
    "matching algorithm",
    "soulmate algorithm",
    "ai matchmaker",
    "匹配分数",
    "匹配测试题",
)

# QG-7: Built-in keyword expansions for structured persona must_avoid category tags
PERSONA_AVOID_CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "politics": ("election", "senator", "congress", "democrat", "republican", "trump", "biden", "政治", "大选"),
    "explicit_sexual_topics": ("nsfw", "one night stand", "friends with benefits", "fwb", "hookup culture"),
    "heavy_cheating_trauma_stories": ("cheated on me", "affair", "mistress", "infidelity", "caught him cheating"),
    "excessive_slang_or_gen_z_brainrot": ("skibidi", "rizzler", "gyatt", "fanum tax", "no cap fr fr"),
}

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


TEMPLATE_PHRASES: tuple[str, ...] = (
    "plot twist:",
    "the lesson?",
    "here's what i learned",
    "turns out",
    "here's the thing",
    "what do you think?",
    "in a world where",
)

OVER_EXPLAIN_PHRASES: tuple[str, ...] = (
    "which means",
    "this shows that",
    "in other words",
    "what this really means",
    "这意味着",
    "这说明",
)

PREACHY_ENDING_PHRASES: tuple[str, ...] = (
    "the takeaway",
    "at the end of the day",
    "remember that",
    "lesson learned",
    "所以我们要",
    "归根结底",
    "一定要记住",
)

CONTRAST_TEMPLATE_RE = re.compile(r"\bit'?s not\s+(?:just\s+)?[^,.!?]{2,40},\s*it'?s\b", re.IGNORECASE)
EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
FORCED_SLANG_WORDS: tuple[str, ...] = ("ngl", "fr fr", "lowkey", "tbh", "bestie", "no cap")


def detect_ai_flavor_11_items(
    text: str,
    persona: Persona | None = None,
    market_pack: MarketPack | None = None,
) -> tuple[int, list[AIFlavorBreakdownItem], list[str]]:
    """PRD-v5.1 QC-1: Deterministic 0-100 AI flavor scorer across 11 inspection dimensions."""

    lowered = text.lower()
    paragraphs = [p.strip() for p in text.splitlines() if p.strip()]
    sentences = [s.strip() for s in re.split(r"[.!?。！？\n]+", text) if s.strip()]
    breakdown: list[AIFlavorBreakdownItem] = []
    flagged_phrases: list[str] = []

    # 1. AI 高频词
    vocab = dict(AI_FLAVOR_PHRASES)
    if market_pack and market_pack.ai_high_freq_words:
        for w in market_pack.ai_high_freq_words:
            vocab.setdefault(str(w).lower(), 0.25)
    hits_1 = [w for w in vocab if re.search(rf"\b{re.escape(w)}\b", lowered)]
    score_1 = min(40, int(sum(vocab[w] * 100 for w in hits_1)))
    flagged_phrases.extend(hits_1)
    breakdown.append(AIFlavorBreakdownItem(item_key="ai_high_freq_words", name="AI 高频词", score=score_1, hits=hits_1))

    # 2. 套式短语
    tpl_list = list(TEMPLATE_PHRASES)
    if market_pack and market_pack.ai_template_phrases:
        for p in market_pack.ai_template_phrases:
            if str(p).lower() not in tpl_list:
                tpl_list.append(str(p).lower())
    hits_2 = [p for p in tpl_list if p in lowered]
    score_2 = min(30, len(hits_2) * 18)
    flagged_phrases.extend(hits_2)
    breakdown.append(AIFlavorBreakdownItem(item_key="template_phrases", name="套式短语", score=score_2, hits=hits_2))

    # 3. 破折号 em dash
    em_dash_count = text.count("—") + text.count("--")
    score_3 = 12 if em_dash_count >= 2 else 0
    breakdown.append(
        AIFlavorBreakdownItem(
            item_key="em_dash",
            name="破折号频率",
            score=score_3,
            hits=[f"出现 {em_dash_count} 次"] if score_3 else [],
        )
    )

    # 4. 对比句式 "It's not X, it's Y"
    contrast_hits = [m.group(0) for m in CONTRAST_TEMPLATE_RE.finditer(text)]
    score_4 = min(20, len(contrast_hits) * 15)
    flagged_phrases.extend(contrast_hits)
    breakdown.append(AIFlavorBreakdownItem(item_key="contrast_pattern", name="对比句式", score=score_4, hits=contrast_hits))

    # 5. 整齐三段式
    score_5 = 0
    hits_5: list[str] = []
    if len(paragraphs) == 3:
        lens = [len(p) for p in paragraphs]
        if max(lens) > 0 and (max(lens) - min(lens)) / max(lens) < 0.12 and min(lens) >= 35:
            score_5 = 10
            hits_5.append("三段字数高度对称")
    breakdown.append(AIFlavorBreakdownItem(item_key="neat_three_part", name="整齐三段式", score=score_5, hits=hits_5))

    # 6. 句长与段落均匀度
    score_6 = 0
    hits_6: list[str] = []
    if len(sentences) >= 4:
        s_lens = [len(s) for s in sentences]
        mean_l = sum(s_lens) / len(s_lens)
        if mean_l > 25:
            var = sum((x - mean_l) ** 2 for x in s_lens) / len(s_lens)
            if (var**0.5) / mean_l < 0.15:
                score_6 = 8
                hits_6.append("句长过于均匀")
    breakdown.append(AIFlavorBreakdownItem(item_key="uniform_length", name="句长与段落均匀度", score=score_6, hits=hits_6))

    # 7. 过度解释
    hits_7 = [p for p in OVER_EXPLAIN_PHRASES if p in lowered]
    score_7 = min(15, len(hits_7) * 10)
    breakdown.append(AIFlavorBreakdownItem(item_key="over_explaining", name="过度解释", score=score_7, hits=hits_7))

    # 8. 收尾说教
    tail = paragraphs[-1].lower() if paragraphs else ""
    hits_8 = [p for p in PREACHY_ENDING_PHRASES if p in tail]
    score_8 = min(20, len(hits_8) * 15)
    breakdown.append(AIFlavorBreakdownItem(item_key="preachy_ending", name="收尾说教", score=score_8, hits=hits_8))

    # 9. 机械 emoji
    emoji_paras = sum(1 for p in paragraphs if EMOJI_RE.search(p))
    score_9 = 10 if (len(paragraphs) >= 3 and emoji_paras == len(paragraphs)) else 0
    breakdown.append(
        AIFlavorBreakdownItem(
            item_key="mechanical_emoji",
            name="机械 emoji 分布",
            score=score_9,
            hits=["每段均含 emoji"] if score_9 else [],
        )
    )

    # 10. 人设习惯偏离
    hits_10: list[str] = []
    style = (persona.writing_style or {}) if persona else {}
    if style.get("casing") == "all_lowercase" and re.search(r"[A-Z]", text):
        hits_10.append("要求全小写但出现大写字母")
    score_10 = 15 if hits_10 else 0
    breakdown.append(AIFlavorBreakdownItem(item_key="persona_deviation", name="人设习惯偏离", score=score_10, hits=hits_10))

    # 11. 刻意装真人
    slang_hits = [w for w in FORCED_SLANG_WORDS if re.search(rf"\b{re.escape(w)}\b", lowered)]
    score_11 = 12 if len(slang_hits) >= 3 else 0
    breakdown.append(
        AIFlavorBreakdownItem(
            item_key="forced_human_slang",
            name="刻意装真人堆叠俚语",
            score=score_11,
            hits=slang_hits if score_11 else [],
        )
    )

    total_100 = min(100, sum(item.score for item in breakdown))
    return total_100, breakdown, list(dict.fromkeys(flagged_phrases))


def detect_ai_flavor(text: str) -> tuple[float, list[str]]:
    total_100, _, flagged = detect_ai_flavor_11_items(text)
    return round(total_100 / 100.0, 3), flagged


def evaluate_brand_substitution(draft: GeneratedDraft, plan: GenerationPlan, brand: Brand) -> dict | None:
    """PRD-v5.1 QC-4 & Skill brand-first-content: Concrete brand substitution test for PR posts."""
    if plan.post_type != "PR贴":
        return None
    combined = f"{draft.body}\n{_flatten_asset_text(draft.asset_payload)}".lower()
    fp = (draft.fit_point or plan.fit_point or "").strip()
    has_fit = bool(fp and fp.lower() in combined)
    used_alias = next(
        (a for a in (brand.approved_aliases or []) if a and a.lower() in draft.body.lower()),
        None,
    )
    questions = list(brand.brand_substitution_questions or []) or [
        "把品牌换成其他同类 App，这个故事是不是只改了一个名字？",
        "读者能不能看出品牌在这段相遇里的作用？",
    ]
    if has_fit:
        clue_desc = (
            f"隐晦称呼「{used_alias}」"
            if used_alias
            else ("无Logo聊天气泡界面" if plan.embed_carrier == "界面" else f"正文轻带 {brand.name}")
        )
        verdict = (
            f"通过：以具体契合细节「{fp}」串联相遇与推进，结合{clue_desc}呈现品牌促成契合见面的作用，"
            f"并非单纯替换 App 名称。"
        )
    else:
        verdict = (
            f"未通过：缺少可观察的契合细节（fit_point），仅凭名字/昵称/界面颜色无法让观众看懂 {brand.name} 的作用，需补充具体共鸣细节。"
        )
    return {
        "passed": has_fit,
        "fit_point": fp,
        "used_alias": used_alias,
        "verdict": verdict,
        "questions": [
            {
                "question": questions[0],
                "assessment": f"已围绕具体契合点「{fp}」展开剧情，而非泛泛换名" if has_fit else "缺少具体契合点，存在仅替换品牌名风险",
            },
            {
                "question": questions[1] if len(questions) > 1 else "读者能否看出品牌作用？",
                "assessment": f"通过「{plan.embed_carrier}」自然呈现品牌促成契合见面的作用" if has_fit else "品牌在故事中的剧情作用偏弱",
            },
        ],
    }


def build_humanizer_self_audit_11(
    draft: GeneratedDraft,
    plan: GenerationPlan,
    brand: Brand,
    persona: Persona,
    checks: list[GateCheckDetail],
    ai_breakdown: list[AIFlavorBreakdownItem],
    brand_sub: dict | None,
) -> list[dict[str, object]]:
    """Map Skill threads-humanizer/SKILL.md 11-item Self-Audit onto deterministic gate evidence."""
    by_ai = {b.item_key: b for b in ai_breakdown}
    by_rule = {c.rule_id: c for c in checks}
    combined = f"{draft.body}\n{_flatten_asset_text(draft.asset_payload)}".lower()
    unverified_hits = [p for p in UNVERIFIED_PRODUCT_MECHANICS if p in combined]

    def _ai_ok(key: str) -> bool:
        item = by_ai.get(key)
        return item is None or item.score == 0

    return [
        {"index": 1, "question": "像一个具体 persona，而不是会写 Threads 的 AI？", "passed": _ai_ok("ai_high_freq_words") and _ai_ok("template_phrases")},
        {"index": 2, "question": "保留了原本的 Hook、反差和传播点？", "passed": bool(draft.references)},
        {"index": 3, "question": "没有未经确认的事实、评论或产品承诺？", "passed": (by_rule.get("QG-6").passed if "QG-6" in by_rule else True) and (by_rule.get("MEM-4").passed if "MEM-4" in by_rule else True)},
        {"index": 4, "question": "没有解释过多，留出读者判断空间？", "passed": _ai_ok("over_explaining")},
        {"index": 5, "question": "没有过度工整的排比、总结或金句？", "passed": _ai_ok("neat_three_part") and _ai_ok("contrast_pattern")},
        {"index": 6, "question": "至少有一个具体动作、原话或生活细节支撑真实感？", "passed": len(draft.body.strip()) >= 30},
        {"index": 7, "question": "句子节奏自然起伏，不是统一长度？", "passed": _ai_ok("uniform_length")},
        {"index": 8, "question": "品牌自然进入剧情并通过品牌替代测试？", "passed": True if plan.post_type != "PR贴" else bool(brand_sub and brand_sub.get("passed"))},
        {"index": 9, "question": "遵守该账号的大小写、措辞和情绪习惯？", "passed": (by_rule.get("QG-7").passed if "QG-7" in by_rule else True) and _ai_ok("persona_deviation")},
        {"index": 10, "question": "结尾停在真实情绪或自然余波，而不是价值升华？", "passed": _ai_ok("preachy_ending")},
        {"index": 11, "question": "未为了植入强行塞入 Quiz、测试、匹配分数等未要求玩法？", "passed": len(unverified_hits) == 0},
    ]


def _run_l1_schema(draft: GeneratedDraft, plan: GenerationPlan, *, lane: str = "dating_story") -> list[GateCheckDetail]:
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

    if lane != "daily_life":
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


def _check_persona_consistency(body: str, combined_text: str, persona: Persona) -> list[str]:
    """QG-7: Validate draft against persona.must_avoid_topics and persona.writing_style."""
    errors: list[str] = []

    for topic in persona.must_avoid_topics or []:
        t = str(topic).strip()
        if not t:
            continue
        key = t.lower()
        mapped_keywords = PERSONA_AVOID_CATEGORY_KEYWORDS.get(key)
        if mapped_keywords:
            for kw in mapped_keywords:
                if kw[0].isascii() and kw.replace(" ", "").isalnum():
                    if re.search(rf"\b{re.escape(kw)}\b", combined_text, re.IGNORECASE):
                        errors.append(f"触碰人设避忌分类 '{t}'（命中词: '{kw}'）")
                        break
                elif kw.lower() in combined_text.lower():
                    errors.append(f"触碰人设避忌分类 '{t}'（命中词: '{kw}'）")
                    break
        else:
            # Custom literal keyword/topic configured on Persona
            if t.isascii() and t.replace(" ", "").isalnum():
                if re.search(rf"\b{re.escape(t)}\b", combined_text, re.IGNORECASE):
                    errors.append(f"触碰人设避忌词 '{t}'")
            elif t.lower() in combined_text.lower():
                errors.append(f"触碰人设避忌词 '{t}'")

    style = persona.writing_style or {}
    casing = style.get("casing")
    if casing == "all_lowercase" and re.search(r"[A-Z]", body):
        errors.append("违反人设写作风格 casing='all_lowercase'（正文出现了英文大写字母）")
    elif casing == "sentence_case":
        first_alpha = re.search(r"[A-Za-z]", body.strip())
        if first_alpha and first_alpha.group(0).islower():
            errors.append("违反人设写作风格 casing='sentence_case'（正文首字母应大写）")
        if re.search(r"(?:^|\s)i(?:'[a-z]+|\s|[,.!?])", body):
            errors.append("违反人设写作风格 casing='sentence_case'（第一人称 I 应大写）")

    return errors


def _run_l2_rules(
    draft: GeneratedDraft,
    plan: GenerationPlan,
    brand: Brand,
    persona: Persona,
    referenced_cases: dict[str, ReferenceCase],
    db: Session | None = None,
    market_pack: MarketPack | None = None,
    lane: str = "dating_story",
) -> list[GateCheckDetail]:
    checks: list[GateCheckDetail] = []
    body = draft.body
    asset_text = _flatten_asset_text(draft.asset_payload)
    combined_text = f"{body}\n{asset_text}"
    is_daily_life = lane == "daily_life"

    # QG-1: 用途越界（日常生活通道不依赖案例骨架）
    if not is_daily_life:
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
    else:
        # BRAND-0: 生活日常贴严格零品牌、零竞品、零交友软件名
        brand0_hits: list[str] = []
        forbidden_terms = [
            "tinder", "hinge", "bumble", "okcupid", "coffee meets bagel", "feeld", "duet",
            *(brand.forbidden_competitors or []),
            *(brand.approved_aliases or []),
        ]
        if brand.name:
            forbidden_terms.append(brand.name)
        for term in dict.fromkeys(t.strip() for t in forbidden_terms if t and t.strip()):
            if re.search(rf"\b{re.escape(term)}\b", combined_text, re.IGNORECASE):
                brand0_hits.append(term)
        checks.append(
            GateCheckDetail(
                rule_id="BRAND-0",
                layer="L2",
                passed=len(brand0_hits) == 0,
                message="日常贴零品牌与零交友软件词检查通过"
                if not brand0_hits
                else f"日常贴禁止出现品牌或交友软件词: {', '.join(brand0_hits)}",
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

        # PRD-v5.1 QC-3: 禁用话术、禁止来源标签句式、单条多线索互斥
        for bp in brand.banned_phrases or []:
            if bp and bp.lower() in combined_text.lower():
                qg3_errors.append(f"命中品牌包禁用话术 '{bp}'")
        for pat_str in brand.forbidden_source_patterns or []:
            if pat_str and pat_str.lower() in combined_text.lower():
                qg3_errors.append(f"命中禁止来源标签句式 '{pat_str}'")

        # PRD-v5.1 QC-3 & 2026-11-25 Duet 文稿边界: 禁止私自编造 Match Quiz / 匹配分数 / 推荐算法
        if not draft.needs_product_check:
            for mech in UNVERIFIED_PRODUCT_MECHANICS:
                if mech in combined_text.lower():
                    qg3_errors.append(
                        f"违反 2026-11-25 文稿边界：禁止为强化植入私自加入未确认玩法 '{mech}'（请改用具体契合细节）"
                    )

        # 检查单条内是否同时使用多种植入线索（文字品牌名 / 隐晦称呼 / 界面）
        clues_used = 0
        if brand_pat.search(body):
            clues_used += 1
        if any(alias and alias.lower() in body.lower() for alias in (brand.approved_aliases or [])):
            clues_used += 1
        if plan.post_type == "PR贴" and plan.embed_carrier == "界面" and draft.asset_payload:
            clues_used += 1
        if clues_used > 1:
            qg3_errors.append("QC-3 冲突：同一条帖子只能使用一种品牌植入线索（文字 / 隐晦称呼 / 界面 不可混用）")

    # PRD-v5.1 §1.4 市场层安全排除清单（MarketPack.safety_exclusions）
    if market_pack and market_pack.safety_exclusions:
        combined_lower = combined_text.lower()
        for raw_ex in market_pack.safety_exclusions:
            ex = str(raw_ex or "").strip()
            if not ex:
                continue
            ex_lower = ex.lower()
            # Map abstract category keys to concrete high-signal redline phrases; also match literal custom terms
            category_terms = {
                "politics": ("vote for", "presidential election", "democrat", "republican", "political party"),
                "minors": ("underage", "high schooler", "16 year old", "17 year old", "minor"),
                "family_drama": ("domestic violence", "child abuse"),
            }
            matched_term: str | None = None
            if ex_lower in category_terms:
                for kw in category_terms[ex_lower]:
                    if re.search(rf"\b{re.escape(kw)}\b", combined_lower):
                        matched_term = kw
                        break
            elif ex_lower not in {"sensitive_social_issues", "competitor_bashing"}:
                if ex.isascii():
                    if re.search(rf"\b{re.escape(ex_lower)}\b", combined_lower):
                        matched_term = ex
                elif ex_lower in combined_lower:
                    matched_term = ex
            if matched_term:
                qg3_errors.append(f"命中市场包({market_pack.market_id})安全排除项 '{ex}'（触发词: {matched_term}）")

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

    # QG-7: 人设一致性（避忌话题与写作风格）
    qg7_errors = _check_persona_consistency(body, combined_text, persona)
    checks.append(
        GateCheckDetail(
            rule_id="QG-7",
            layer="L2",
            passed=len(qg7_errors) == 0,
            message=f"符合人设 '{persona.persona_key}' 风格与避忌约束" if not qg7_errors else "; ".join(qg7_errors),
        )
    )

    # PRD-v5.1 MEM-4: 帖子记忆矛盾检测（命中即阻断）
    if db is not None and persona.account_id:
        from app.services.memory import detect_memory_contradictions

        mem_res = detect_memory_contradictions(db, persona.account_id, body)
        mem_msgs = [
            f"与历史记忆({c.conflict_field}: 曾说'{c.previous_fact}', 本稿'{c.draft_fact}'"
            + (" [已删帖]" if c.is_deleted_post else "")
            + f", 原文片段: \"{c.source_excerpt[:60]}\")"
            for c in mem_res.conflicts
        ]
        checks.append(
            GateCheckDetail(
                rule_id="MEM-4",
                layer="L2",
                passed=not mem_res.has_contradiction,
                message="与账号历史帖子记忆无矛盾" if not mem_res.has_contradiction else "; ".join(mem_msgs),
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
    *,
    allow_rewrite: bool = True,
    lane: str = "dating_story",
) -> tuple[GeneratedDraft, GateReport]:
    """Execute L1 -> L2 -> L3 (optional auto-rewrite) -> L4 (QG-5 grounding for dating_story) pipeline.

    When `allow_rewrite=False` (human manual save), never mutates `draft.body`.
    When `lane='daily_life'`, skips case-element QG-1/QG-5 and enforces BRAND-0 zero-brand rules.
    """

    all_case_ids = (
        ({plan.skeleton_case_id} if plan.skeleton_case_id else set())
        | {e.case_id for e in plan.elements}
        | {r.case_id for r in draft.references if r.case_id}
    )
    referenced_cases = _load_referenced_cases(db, all_case_ids) if lane != "daily_life" else {}

    checks: list[GateCheckDetail] = []
    warnings: list[str] = []

    # Optional mandatory threads-humanizer pass on AI drafts (NEVER run on human manual save)
    if allow_rewrite:
        draft, humanizer_applied = llm_provider.humanize_draft(draft, plan, brand, persona)
    else:
        humanizer_applied = False

    market_pack = db.get(MarketPack, brand.market) if brand.market else None

    def _blocked_report(layer: str) -> GateReport:
        s100, bd, _ = detect_ai_flavor_11_items(draft.body, persona, market_pack)
        b_sub = evaluate_brand_substitution(draft, plan, brand)
        audit11 = build_humanizer_self_audit_11(draft, plan, brand, persona, checks, bd, b_sub)
        return GateReport(
            passed=False,
            blocked_layer=layer,  # type: ignore[arg-type]
            ai_flavor_score=round(s100 / 100.0, 3),
            ai_flavor_score_100=s100,
            ai_flavor_breakdown=bd,
            brand_substitution_check=b_sub,
            humanizer_applied=humanizer_applied,
            self_audit_11=audit11,
            checks=checks,
        )

    # L1 Schema
    l1_checks = _run_l1_schema(draft, plan, lane=lane)
    checks.extend(l1_checks)
    if any(not c.passed for c in l1_checks):
        return draft, _blocked_report("L1")

    # L2 Deterministic Rules
    l2_checks = _run_l2_rules(
        draft, plan, brand, persona, referenced_cases, db=db, market_pack=market_pack, lane=lane
    )
    checks.extend(l2_checks)
    if any(not c.passed for c in l2_checks):
        return draft, _blocked_report("L2")

    # L2 Semantic Memory Contradiction Check (MEM-4 semantic layer via LLMProvider)
    if persona.account_id:
        from app.models.memory_engage import PostMemory

        past_mems = list(
            db.scalars(
                select(PostMemory)
                .where(PostMemory.account_id == persona.account_id)
                .order_by(PostMemory.created_at.desc())
                .limit(15)
            ).all()
        )
        if past_mems:
            mem_payload = [
                {"memory_id": m.id, "body": m.body[:220], "is_deleted": bool(m.is_deleted)}
                for m in past_mems
            ]
            sem_conflicts = llm_provider.check_semantic_contradictions(draft.body, mem_payload)
            if sem_conflicts:
                msgs = [
                    f"语义记忆矛盾（曾说「{c['previous_fact']}」vs 本稿「{c['draft_fact']}」，原帖: \"{c['source_excerpt'][:60]}\"）"
                    for c in sem_conflicts
                ]
                checks.append(
                    GateCheckDetail(
                        rule_id="MEM-4-SEMANTIC",
                        layer="L2",
                        passed=False,
                        message="; ".join(msgs),
                    )
                )
                return draft, _blocked_report("L2")

    # L3 AI Flavor Detection (PRD-v5.1 QC-1 0-100 / 11-item breakdown) + Auto-Rewrite Loop
    score_100, ai_breakdown, flagged = detect_ai_flavor_11_items(draft.body, persona, market_pack)
    ai_score = round(score_100 / 100.0, 3)
    rewrite_attempts = 0
    while allow_rewrite and ai_score > L3_AI_FLAVOR_THRESHOLD and rewrite_attempts < MAX_L3_REWRITE_ATTEMPTS:
        rewrite_attempts += 1
        draft = llm_provider.rewrite_reduce_ai_flavor(draft, plan, brand, persona, flagged)
        # Re-verify L1 & L2 after rewrite to ensure skeleton/fit_point/constraints were not broken
        re_l1 = _run_l1_schema(draft, plan, lane=lane)
        re_l2 = _run_l2_rules(draft, plan, brand, persona, referenced_cases, db=db, lane=lane)
        if any(not c.passed for c in re_l1):
            checks.extend(re_l1)
            return draft, GateReport(
                passed=False,
                blocked_layer="L1",
                ai_flavor_score=ai_score,
                ai_flavor_score_100=score_100,
                ai_flavor_breakdown=ai_breakdown,
                rewrite_attempts=rewrite_attempts,
                checks=checks,
            )
        if any(not c.passed for c in re_l2):
            checks.extend(re_l2)
            return draft, GateReport(
                passed=False,
                blocked_layer="L2",
                ai_flavor_score=ai_score,
                ai_flavor_score_100=score_100,
                ai_flavor_breakdown=ai_breakdown,
                rewrite_attempts=rewrite_attempts,
                checks=checks,
            )
        score_100, ai_breakdown, flagged = detect_ai_flavor_11_items(draft.body, persona, market_pack)
        ai_score = round(score_100 / 100.0, 3)

    l3_passed = ai_score <= L3_AI_FLAVOR_THRESHOLD
    checks.append(
        GateCheckDetail(
            rule_id="L3-AI-FLAVOR",
            layer="L3",
            passed=l3_passed,
            message=f"AI 味得分 {score_100}/100（阈值 40，改写 {rewrite_attempts} 次）"
            + (f"；命中: {', '.join(flagged)}" if flagged else ""),
        )
    )
    if not l3_passed:
        return draft, GateReport(
            passed=False,
            blocked_layer="L3",
            ai_flavor_score=ai_score,
            ai_flavor_score_100=score_100,
            ai_flavor_breakdown=ai_breakdown,
            rewrite_attempts=rewrite_attempts,
            checks=checks,
        )

    # L4 Semantic Element Grounding (QG-5) + Brand Substitution Check (QC-4)
    brand_sub = evaluate_brand_substitution(draft, plan, brand)
    if lane == "daily_life":
        kept_refs = list(draft.references)
        removed_ids = []
        l4_ok = True
        checks.append(
            GateCheckDetail(
                rule_id="QG-5",
                layer="L4",
                passed=True,
                message="生活日常通道不依赖案例骨架，跳过 QG-5 元素落点强校验",
            )
        )
    else:
        grounding_map = llm_provider.verify_element_grounding(draft, plan)
        kept_refs = []
        removed_ids = []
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
    self_audit_11 = build_humanizer_self_audit_11(draft, plan, brand, persona, checks, ai_breakdown, brand_sub)
    if not l4_ok:
        return draft, GateReport(
            passed=False,
            blocked_layer="L4",
            ai_flavor_score=ai_score,
            ai_flavor_score_100=score_100,
            ai_flavor_breakdown=ai_breakdown,
            brand_substitution_check=brand_sub,
            humanizer_applied=humanizer_applied,
            self_audit_11=self_audit_11,
            rewrite_attempts=rewrite_attempts,
            removed_ungrounded_elements=removed_ids,
            warnings=warnings,
            checks=checks,
        )

    return draft, GateReport(
        passed=True,
        blocked_layer=None,
        ai_flavor_score=ai_score,
        ai_flavor_score_100=score_100,
        ai_flavor_breakdown=ai_breakdown,
        brand_substitution_check=brand_sub,
        humanizer_applied=humanizer_applied,
        self_audit_11=self_audit_11,
        rewrite_attempts=rewrite_attempts,
        removed_ungrounded_elements=removed_ids,
        warnings=warnings,
        checks=checks,
    )
