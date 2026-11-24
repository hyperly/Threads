from __future__ import annotations

import hashlib
import json
import re
from abc import ABC, abstractmethod
from typing import Any

import httpx

from app.core.config import settings
from app.models.account import Persona
from app.models.brand import Brand
from app.schemas.generation import GeneratedDraft, GenerationPlan, ReferenceAttribution


class LLMProvider(ABC):
    """Provider interface for structured content generation, L3 rewrite, and L4 grounding eval."""

    @abstractmethod
    def generate_draft(self, plan: GenerationPlan, brand: Brand, persona: Persona) -> GeneratedDraft:
        raise NotImplementedError

    @abstractmethod
    def rewrite_reduce_ai_flavor(
        self,
        draft: GeneratedDraft,
        plan: GenerationPlan,
        brand: Brand,
        persona: Persona,
        flagged_phrases: list[str],
    ) -> GeneratedDraft:
        raise NotImplementedError

    @abstractmethod
    def verify_element_grounding(self, draft: GeneratedDraft, plan: GenerationPlan) -> dict[str, str | None]:
        """Return mapping element_id -> grounded text span (or None if not grounded)."""
        raise NotImplementedError


def _apply_persona_casing(text: str, persona: Persona) -> str:
    casing = (persona.writing_style or {}).get("casing")
    if casing == "all_lowercase":
        return text.lower()
    return text


class RuleBasedMockLLMProvider(LLMProvider):
    """Deterministic local provider for offline dev, testing, and 4x10 P0-2 gate validation."""

    _SHORT_STORY_TEMPLATES = [
        (
            "told a guy i have a brutal work trip to {city} on monday.\n\n"
            "instead of sending a vague 'let me know when you're free', he replied 'saturday, 5pm, {activity} near the park.'\n\n"
            "{brand_line}"
            "he showed up ten minutes early with two iced matchas.\n\n"
            "{closing}"
        ),
        (
            "casually mentioned i was free for exactly two hours before catching a train to {city}.\n\n"
            "he didn't stall. he booked {activity} two blocks from the station and mapped out the walk back.\n\n"
            "{brand_line}"
            "we talked until the boarding alert went off.\n\n"
            "{closing}"
        ),
        (
            "went on a third date where we both admitted we hate small talk.\n\n"
            "so we skipped the loud bar and spent an hour doing {activity} instead.\n\n"
            "{brand_line}"
            "he remembered my coffee order from two weeks ago without making a thing of it.\n\n"
            "{closing}"
        ),
    ]

    _NEGATIVE_STORY_TEMPLATES = [
        (
            "him: 'honestly {hobby} is super easy once you watch a tutorial.'\n"
            "me: 'have you tried it?'\n"
            "him: 'no, i read a thread about it.'\n"
            "me, who has done {hobby} every weekend for three years: 'wild.'\n\n"
            "{closing}"
        ),
        (
            "he spent a month insisting he hated labels and wanted zero expectations.\n\n"
            "the second i mentioned grabbing {activity} with a friend on friday, suddenly he had a whole speech about 'loyalty'.\n\n"
            "{closing}"
        ),
    ]

    _CHAT_LOG_TEMPLATES = [
        (
            "sent the clumsiest opener of my life about {fit_or_topic} and somehow we already have a second hangout locked in.",
            [
                {"sender": "me", "text": "quick question: do you actually like {fit_or_topic} or is that just for aesthetics?"},
                {"sender": "them", "text": "bold opening. i've got strong opinions and three local recommendations ready."},
                {"sender": "me", "text": "alright prove it, thursday at 7?"},
                {"sender": "them", "text": "done. loser buys dessert after."},
            ],
        ),
        (
            "my thumbs completely betrayed me on the first message about {fit_or_topic}, and it ended up being the best convo all week.",
            [
                {"sender": "me", "text": "meant to ask about your {fit_or_topic} spot and my phone autocorrected it to 'soup tournament'."},
                {"sender": "them", "text": "honestly i would attend a soup tournament before a regular coffee date."},
                {"sender": "me", "text": "fair point. ramen + {fit_or_topic} this sunday?"},
                {"sender": "them", "text": "you had me at ramen. count me in."},
            ],
        ),
    ]

    _PROFILE_CARD_TEMPLATES = [
        (
            "in a sea of blurry gym mirror selfies, this kind of energy wins every time.",
            {
                "first_name": "leo",
                "age": 28,
                "interest_tags": ["{fit_or_topic}", "early morning coffee", "used bookstores"],
                "prompts": [
                    {"question": "green flag i look for", "answer": "someone who actually suggests a time and place"},
                    {"question": "sunday routine", "answer": "two hours of {fit_or_topic}, then hunting for the best bakery croissant"},
                    {"question": "unreasonably proud of", "answer": "my grandma's chili oil recipe and keeping three ferns alive"},
                ],
            },
        ),
        (
            "zero clichés, actual personality, and a surprisingly solid sunday plan.",
            {
                "first_name": "sam",
                "age": 29,
                "interest_tags": ["{fit_or_topic}", "film photography", "street tacos"],
                "prompts": [
                    {"question": "way to win me over", "answer": "bring strong opinions about {fit_or_topic}"},
                    {"question": "ideal first hangout", "answer": "a quick walk and a spot where we can actually hear each other"},
                    {"question": "weirdly specific skill", "answer": "parallel parking on the first try in brooklyn"},
                ],
            },
        ),
    ]

    _ASK_TEMPLATES = [
        "honest question for people dating right now: what is one tiny green flag around {topic} that instantly makes you relax?",
        "curious what everyone's cutoff is: what's the funniest low-effort date invite around {topic} that makes you chuckle looking back?",
        "people who actually enjoy first dates: what's one small habit around {topic} that immediately tells you someone is worth seeing again?",
    ]

    _CITIES = ["chicago", "boston", "austin", "seattle", "denver"]

    def _variant_index(self, plan: GenerationPlan, mod: int) -> int:
        digest = hashlib.sha256(f"{plan.plan_id}:{plan.topic}:{plan.skeleton_case_id}".encode()).hexdigest()
        return int(digest[:8], 16) % mod

    def generate_draft(self, plan: GenerationPlan, brand: Brand, persona: Persona) -> GeneratedDraft:
        idx = self._variant_index(plan, 100)
        city = self._CITIES[idx % len(self._CITIES)]
        fit_or_topic = plan.fit_point or plan.topic or "late-night ramen"

        has_comment_slot = any(e.slot == "评论入口" for e in plan.elements)
        closing = "what's the greenest flag someone has pulled for you lately?" if has_comment_slot else "this morning: 'what time are you back?'"

        asset_payload: dict[str, Any] | None = None
        needs_product_check = False

        if plan.genre == "short-story":
            if plan.skeleton_valence == "负向":
                tpl = self._NEGATIVE_STORY_TEMPLATES[idx % len(self._NEGATIVE_STORY_TEMPLATES)]
                body = tpl.format(hobby=fit_or_topic, activity=fit_or_topic, closing=closing)
            else:
                tpl = self._SHORT_STORY_TEMPLATES[idx % len(self._SHORT_STORY_TEMPLATES)]
                if plan.post_type == "PR贴" and plan.embed_carrier == "文字":
                    brand_line = f"we matched on {brand.name} over {fit_or_topic}, which honestly, fair.\n\n"
                else:
                    brand_line = ""
                body = tpl.format(city=city, activity=fit_or_topic, brand_line=brand_line, closing=closing)
        elif plan.genre == "chat-log":
            cap_tpl, msgs_tpl = self._CHAT_LOG_TEMPLATES[idx % len(self._CHAT_LOG_TEMPLATES)]
            body = cap_tpl.format(fit_or_topic=fit_or_topic)
            if has_comment_slot:
                body = f"{body} drop your funniest opener fail."
            theme = (brand.visual_assets or {}).get("chat_log_theme", {})
            asset_payload = {
                "brand_name": brand.name if plan.post_type == "PR贴" else "",
                "theme": theme,
                "match_tag": fit_or_topic,
                "messages": [
                    {"sender": m["sender"], "text": m["text"].format(fit_or_topic=fit_or_topic)} for m in msgs_tpl
                ],
            }
        elif plan.genre == "profile-card":
            cap_tpl, card_tpl = self._PROFILE_CARD_TEMPLATES[idx % len(self._PROFILE_CARD_TEMPLATES)]
            body = cap_tpl
            theme = (brand.visual_assets or {}).get("profile_card_theme", {})
            asset_payload = {
                "brand_name": brand.name if plan.post_type == "PR贴" else "",
                "theme": theme,
                "first_name": card_tpl["first_name"],
                "age": card_tpl["age"],
                "interest_tags": [t.format(fit_or_topic=fit_or_topic) for t in card_tpl["interest_tags"]],
                "prompts": [
                    {"question": p["question"], "answer": p["answer"].format(fit_or_topic=fit_or_topic)}
                    for p in card_tpl["prompts"]
                ],
            }
        else:  # ask
            tpl = self._ASK_TEMPLATES[idx % len(self._ASK_TEMPLATES)]
            body = tpl.format(topic=fit_or_topic)

        body = _apply_persona_casing(body.strip(), persona)

        references = [
            ReferenceAttribution(
                element_id=elem.element_id,
                case_id=elem.case_id,
                role=elem.role,
                slot=elem.slot,
                borrow_and_modify=f"借用 {elem.role}（{elem.mechanism[:24]}），替换为围绕「{fit_or_topic}」的原创场景",
            )
            for elem in plan.elements
        ]

        comment_angles = [
            f"分享一次因为 {fit_or_topic} 破冰成功的约会经历",
            "讨论「直接给时间地点」和「含糊寒暄」的差别",
            "问读者第一印象里最加分的小细节是什么",
        ]

        return GeneratedDraft(
            body=body,
            asset_payload=asset_payload,
            embed_carrier=plan.embed_carrier,
            fit_point=plan.fit_point if plan.post_type == "PR贴" else None,
            references=references,
            is_concept=plan.is_concept,
            needs_product_check=needs_product_check,
            downgrade_reason=plan.downgrade_reason,
            comment_angles=comment_angles,
        )

    def rewrite_reduce_ai_flavor(
        self,
        draft: GeneratedDraft,
        plan: GenerationPlan,
        brand: Brand,
        persona: Persona,
        flagged_phrases: list[str],
    ) -> GeneratedDraft:
        """Remove AI-flavored phrases while strictly preserving skeleton structure and fit_point."""

        rewritten = draft.body
        replacements = {
            "in a world where": "when",
            "delve into": "get into",
            "delve": "dig",
            "testament to": "proof of",
            "testament": "proof",
            "landscape": "scene",
            "game-changer": "huge upgrade",
            "tapestry": "mix",
            "seamlessly": "easily",
            "foster": "build",
            "elevate": "upgrade",
            "it's not just about": "it's about",
        }
        for phrase in flagged_phrases:
            repl = replacements.get(phrase.lower(), "")
            rewritten = re.sub(re.escape(phrase), repl, rewritten, flags=re.IGNORECASE)
        rewritten = re.sub(r"[ \t]{2,}", " ", rewritten).strip()
        rewritten = _apply_persona_casing(rewritten, persona)

        return draft.model_copy(update={"body": rewritten})

    def verify_element_grounding(self, draft: GeneratedDraft, plan: GenerationPlan) -> dict[str, str | None]:
        """Heuristic L4 grounding check: verify each planned element has a concrete span in draft."""

        results: dict[str, str | None] = {}
        body = draft.body.strip()
        lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
        has_asset = bool(draft.asset_payload)

        for ref in draft.references:
            if ref.slot == "骨架":
                results[ref.element_id] = lines[0][:80] if lines else None
            elif ref.slot == "骨架细节":
                if has_asset and ref.role == "视觉证据":
                    results[ref.element_id] = "[rendered asset payload]"
                elif len(lines) >= 2:
                    results[ref.element_id] = lines[min(1, len(lines) - 1)][:80]
                else:
                    results[ref.element_id] = body[:80] if body else None
            elif ref.slot == "辅助":
                # Auxiliary contrast/metaphor should appear in body
                if len(body) >= 40:
                    results[ref.element_id] = lines[min(1, len(lines) - 1)][:80]
                else:
                    results[ref.element_id] = None
            elif ref.slot == "评论入口":
                if "?" in body or any(w in body.lower() for w in ("drop ", "what's", "curious", "share")):
                    results[ref.element_id] = lines[-1][:80] if lines else body[-80:]
                else:
                    results[ref.element_id] = None
            else:
                results[ref.element_id] = body[:60] if body else None

        return results


class OpenAICompatibleLLMProvider(LLMProvider):
    """Production LLMProvider using OpenAI-compatible Chat Completions JSON mode."""

    def __init__(self, api_key: str, base_url: str, model: str, timeout: float = 45.0) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def _call_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.7,
        }
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            return json.loads(content)

    def generate_draft(self, plan: GenerationPlan, brand: Brand, persona: Persona) -> GeneratedDraft:
        system_prompt = (
            "You are a native Threads content writer following PRD-v3 and doc/case-library.md rules. "
            "Return ONLY a valid JSON object matching this exact schema:\n"
            "{\n"
            '  "body": "string (<= 500 chars, natural Threads post, no brand name in first sentence)",\n'
            '  "asset_payload": "object or null (required for chat-log and profile-card; null for short-story and ask)",\n'
            '  "embed_carrier": "文字 | 界面 | 无",\n'
            '  "fit_point": "string or null (required when post_type is PR贴 and must appear verbatim in body or asset_payload)",\n'
            '  "references": [{"element_id": "...", "case_id": "...", "role": "...", "slot": "...", "borrow_and_modify": "..."}],\n'
            '  "is_concept": boolean,\n'
            '  "needs_product_check": boolean,\n'
            '  "downgrade_reason": "string or null",\n'
            '  "comment_angles": ["at least 3 concise Chinese or English comment angles"]\n'
            "}\n"
            "Strict constraints:\n"
            "1. Never copy 5+ consecutive words from any reference case.\n"
            "2. Never put the brand name in the first sentence. If embed_carrier is '界面', NEVER mention brand name in body.\n"
            "3. Never default to repetitive phrasing like 'the guy from Duet' or 'the girl from Duet'.\n"
            "4. Never mention forbidden competitors (Hinge, Tinder, Bumble, Raya, Coffee Meets Bagel).\n"
            "5. Avoid AI clichés (delve, testament, landscape, tapestry, game-changer, seamlessly, in a world where).\n"
            "6. If post_type is 'PR贴', include fit_point naturally and follow 'compatibility first, then meeting'."
        )
        user_prompt = json.dumps(
            {
                "plan": plan.model_dump(),
                "brand": {
                    "name": brand.name,
                    "tone": brand.brand_tone,
                    "dos": brand.dos,
                    "donts": brand.donts,
                    "forbidden_competitors": brand.forbidden_competitors,
                    "verified_features": brand.verified_features,
                    "visual_assets": brand.visual_assets,
                },
                "persona": {
                    "name": persona.name,
                    "backstory": persona.backstory,
                    "writing_style": persona.writing_style,
                    "must_avoid": persona.must_avoid_topics,
                },
            },
            ensure_ascii=False,
        )
        data = self._call_json(system_prompt, user_prompt)
        # Normalize defaults so minor LLM omissions don't break schema validation
        data.setdefault("embed_carrier", plan.embed_carrier)
        data.setdefault("is_concept", plan.is_concept)
        data.setdefault("downgrade_reason", plan.downgrade_reason)
        if plan.post_type == "PR贴" and not data.get("fit_point"):
            data["fit_point"] = plan.fit_point
        if not data.get("references"):
            data["references"] = [
                {
                    "element_id": e.element_id,
                    "case_id": e.case_id,
                    "role": e.role,
                    "slot": e.slot,
                    "borrow_and_modify": f"借鉴 {e.role}，结合选题「{plan.topic}」改写",
                }
                for e in plan.elements
            ]
        return GeneratedDraft.model_validate(data)

    def rewrite_reduce_ai_flavor(
        self,
        draft: GeneratedDraft,
        plan: GenerationPlan,
        brand: Brand,
        persona: Persona,
        flagged_phrases: list[str],
    ) -> GeneratedDraft:
        system_prompt = (
            "Rewrite the Threads draft to remove AI-sounding phrasing while STRICTLY preserving the story "
            "skeleton node order, persona style, and fit_point. Return strict JSON: {body}."
        )
        user_prompt = json.dumps(
            {
                "original_body": draft.body,
                "flagged_phrases": flagged_phrases,
                "fit_point": plan.fit_point,
                "writing_style": persona.writing_style,
            },
            ensure_ascii=False,
        )
        data = self._call_json(system_prompt, user_prompt)
        return draft.model_copy(update={"body": str(data.get("body", draft.body)).strip()})

    def verify_element_grounding(self, draft: GeneratedDraft, plan: GenerationPlan) -> dict[str, str | None]:
        system_prompt = (
            "Check whether each referenced element actually appears in the draft. "
            "Return JSON object mapping element_id to the exact grounded text snippet, or null if not present."
        )
        user_prompt = json.dumps(
            {
                "body": draft.body,
                "asset_payload": draft.asset_payload,
                "references": [r.model_dump() for r in draft.references],
            },
            ensure_ascii=False,
        )
        data = self._call_json(system_prompt, user_prompt)
        return {r.element_id: data.get(r.element_id) for r in draft.references}


def get_llm_provider() -> LLMProvider:
    if settings.llm_api_key and settings.llm_provider != "mock":
        return OpenAICompatibleLLMProvider(
            api_key=settings.llm_api_key,
            base_url=settings.llm_base_url,
            model=settings.llm_model,
        )
    return RuleBasedMockLLMProvider()
