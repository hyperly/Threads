"""Multi-provider LLM Gateway: routing, fallback, enterprise BYOK, token/USD metering, budgets & prompt versions (§2.9)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.tenancy import DEFAULT_TENANT_ID, DEFAULT_WORKSPACE_ID
from app.models.account import Persona
from app.models.brand import Brand
from app.models.commercial import PromptTemplate, TenantLlmConfig, UsageRecord
from app.schemas.generation import GeneratedDraft, GenerationPlan
from app.services.llm_provider import (
    LLMProvider,
    OpenAICompatibleLLMProvider,
    RuleBasedMockLLMProvider,
    get_llm_provider,
)

# Default OpenAI-compatible base URLs & rough USD / 1K token pricing by provider
PROVIDER_DEFAULTS: dict[str, dict[str, Any]] = {
    "deepseek": {
        "base_url": "https://api.deepseek.com/v1",
        "default_model": "deepseek-chat",
        "usd_per_1k_prompt": 0.00027,
        "usd_per_1k_completion": 0.00110,
        "region": "CN",
    },
    "openai": {
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
        "usd_per_1k_prompt": 0.00015,
        "usd_per_1k_completion": 0.00060,
        "region": "US",
    },
    "anthropic": {
        "base_url": "https://api.anthropic.com/v1",
        "default_model": "claude-3-5-sonnet-latest",
        "usd_per_1k_prompt": 0.00300,
        "usd_per_1k_completion": 0.01500,
        "region": "US",
    },
    "azure": {
        "base_url": "",
        "default_model": "gpt-4o",
        "usd_per_1k_prompt": 0.00250,
        "usd_per_1k_completion": 0.01000,
        "region": "US/EU",
    },
    "mock": {
        "base_url": "",
        "default_model": "mock-deterministic",
        "usd_per_1k_prompt": 0.0,
        "usd_per_1k_completion": 0.0,
        "region": "LOCAL",
    },
}


@dataclass(frozen=True)
class ResolvedLlmRoute:
    provider: str
    model: str
    base_url: str
    api_key: str
    use_byok: bool
    fallback_provider: str | None = None
    fallback_model: str | None = None
    daily_token_limit: int | None = None
    monthly_budget_usd: float | None = None


def estimate_tokens(text: str) -> int:
    """Fast heuristic token estimator (~4 chars/token) when provider omits usage metadata."""
    return max(1, len((text or "").strip()) // 4)


def estimate_cost_usd(provider: str, prompt_tokens: int, completion_tokens: int) -> float:
    meta = PROVIDER_DEFAULTS.get(provider, PROVIDER_DEFAULTS["mock"])
    cost = (prompt_tokens / 1000.0) * float(meta["usd_per_1k_prompt"]) + (
        completion_tokens / 1000.0
    ) * float(meta["usd_per_1k_completion"])
    return round(cost, 6)


def resolve_tenant_llm_route(db: Session, tenant_id: str | None = None) -> ResolvedLlmRoute:
    """Resolve effective LLM provider/model/key for current tenant (BYOK overrides platform key)."""
    eff_tid = tenant_id or db.info.get("tenant_id") or DEFAULT_TENANT_ID
    cfg = db.scalar(
        select(TenantLlmConfig)
        .where(TenantLlmConfig.tenant_id == eff_tid, TenantLlmConfig.is_active.is_(True))
        .execution_options(skip_tenant_filter=True)
    )
    if cfg is not None:
        p = (cfg.provider or "deepseek").strip().lower()
        defaults = PROVIDER_DEFAULTS.get(p, PROVIDER_DEFAULTS["deepseek"])
        use_byok = bool(cfg.use_byok and (cfg.api_key_encrypted or "").strip())
        api_key = cfg.api_key_encrypted.strip() if use_byok else (settings.llm_api_key or "").strip()
        return ResolvedLlmRoute(
            provider=p,
            model=(cfg.model or defaults["default_model"]).strip(),
            base_url=(cfg.base_url or defaults["base_url"]).strip(),
            api_key=api_key,
            use_byok=use_byok,
            fallback_provider=cfg.fallback_provider,
            fallback_model=cfg.fallback_model,
            daily_token_limit=cfg.daily_token_limit,
            monthly_budget_usd=cfg.monthly_budget_usd,
        )

    # Platform default
    p = (settings.llm_provider or "mock").strip().lower()
    if p == "openai" and "deepseek" in (settings.llm_base_url or "").lower():
        p = "deepseek"
    return ResolvedLlmRoute(
        provider=p,
        model=settings.llm_model,
        base_url=settings.llm_base_url,
        api_key=(settings.llm_api_key or "").strip(),
        use_byok=False,
    )


def enforce_llm_budget(db: Session, route: ResolvedLlmRoute, *, tenant_id: str | None = None) -> None:
    """Enforce tenant daily token limit & monthly USD budget before invoking LLM (skipped for BYOK if unset)."""
    if route.daily_token_limit is None and route.monthly_budget_usd is None:
        return
    eff_tid = tenant_id or db.info.get("tenant_id") or DEFAULT_TENANT_ID
    now = datetime.now(timezone.utc)

    if route.daily_token_limit is not None:
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        used_today = int(
            db.scalar(
                select(func.coalesce(func.sum(UsageRecord.total_tokens), 0))
                .where(UsageRecord.tenant_id == eff_tid, UsageRecord.created_at >= day_start)
                .execution_options(skip_tenant_filter=True)
            )
            or 0
        )
        if used_today >= route.daily_token_limit:
            raise HTTPException(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                detail=f"已达到租户每日 LLM Token 上限（{used_today}/{route.daily_token_limit}），请明日再试或调整预算上限",
            )

    if route.monthly_budget_usd is not None:
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        spent_month = float(
            db.scalar(
                select(func.coalesce(func.sum(UsageRecord.estimated_cost_usd), 0.0))
                .where(UsageRecord.tenant_id == eff_tid, UsageRecord.created_at >= month_start)
                .execution_options(skip_tenant_filter=True)
            )
            or 0.0
        )
        if spent_month >= route.monthly_budget_usd:
            raise HTTPException(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                detail=f"已达到租户本月 LLM 消费预算上限（${spent_month:.4f}/${route.monthly_budget_usd:.2f}），请调高预算或配置自有 BYOK 密钥",
            )


def resolve_prompt_template(db: Session, key: str = "draft_generation") -> tuple[str, str | None]:
    """Return (version_label, template_body_or_none) prioritizing tenant active template -> platform active -> builtin."""
    tid = db.info.get("tenant_id")
    if tid:
        tenant_tpl = db.scalar(
            select(PromptTemplate)
            .where(
                PromptTemplate.tenant_id == tid,
                PromptTemplate.key == key,
                PromptTemplate.is_active.is_(True),
            )
            .order_by(PromptTemplate.version.desc())
        )
        if tenant_tpl is not None:
            return f"{key}:v{tenant_tpl.version}", tenant_tpl.body

    platform_tpl = db.scalar(
        select(PromptTemplate)
        .where(
            PromptTemplate.tenant_id.is_(None),
            PromptTemplate.key == key,
            PromptTemplate.is_active.is_(True),
        )
        .order_by(PromptTemplate.version.desc())
        .execution_options(skip_tenant_filter=True)
    )
    if platform_tpl is not None:
        return f"platform:{key}:v{platform_tpl.version}", platform_tpl.body

    return f"builtin:{key}:v1", None


def record_llm_usage(
    db: Session,
    *,
    route: ResolvedLlmRoute,
    operation: str,
    prompt_tokens: int,
    completion_tokens: int,
    latency_ms: int,
    prompt_template_version: str | None = None,
    commit: bool = False,
) -> UsageRecord:
    """Persist a tenant+workspace scoped LLM UsageRecord."""
    total = max(0, int(prompt_tokens) + int(completion_tokens))
    cost = 0.0 if route.use_byok else estimate_cost_usd(route.provider, prompt_tokens, completion_tokens)
    rec = UsageRecord(
        tenant_id=db.info.get("tenant_id") or DEFAULT_TENANT_ID,
        workspace_id=db.info.get("workspace_id") or DEFAULT_WORKSPACE_ID,
        provider=route.provider,
        model=route.model,
        operation=operation,
        prompt_tokens=int(prompt_tokens),
        completion_tokens=int(completion_tokens),
        total_tokens=total,
        estimated_cost_usd=cost,
        used_byok=route.use_byok,
        latency_ms=max(0, int(latency_ms)),
        prompt_template_version=prompt_template_version,
    )
    db.add(rec)
    if commit:
        db.commit()
    else:
        db.flush()
    return rec


def _instantiate_provider(route: ResolvedLlmRoute) -> LLMProvider:
    if route.provider == "mock" or not route.api_key:
        return RuleBasedMockLLMProvider()
    if route.provider in {"deepseek", "openai", "azure", "anthropic"}:
        return OpenAICompatibleLLMProvider(
            api_key=route.api_key,
            base_url=route.base_url or PROVIDER_DEFAULTS["openai"]["base_url"],
            model=route.model,
        )
    return get_llm_provider()


class MeteredLLMGateway(LLMProvider):
    """Wraps tenant-routed LLM providers with pre-call budget checks, fallback routing, and usage metering."""

    def __init__(self, db: Session, *, base_provider: LLMProvider | None = None) -> None:
        self.db = db
        self.route = resolve_tenant_llm_route(db)
        self.primary: LLMProvider = base_provider or _instantiate_provider(self.route)
        self.last_template_version: str | None = None

    def _run_with_fallback(self, fn_name: str, *args, **kwargs):
        enforce_llm_budget(self.db, self.route)
        t0 = time.monotonic()
        try:
            res = getattr(self.primary, fn_name)(*args, **kwargs)
        except Exception:
            if self.route.fallback_provider:
                fb_route = ResolvedLlmRoute(
                    provider=self.route.fallback_provider,
                    model=self.route.fallback_model
                    or PROVIDER_DEFAULTS.get(self.route.fallback_provider, {}).get("default_model", "mock"),
                    base_url=PROVIDER_DEFAULTS.get(self.route.fallback_provider, {}).get("base_url", ""),
                    api_key=self.route.api_key,
                    use_byok=self.route.use_byok,
                )
                fb_provider = _instantiate_provider(fb_route)
                res = getattr(fb_provider, fn_name)(*args, **kwargs)
            else:
                raise
        elapsed_ms = int((time.monotonic() - t0) * 1000)
        return res, elapsed_ms

    def generate_draft(self, plan: GenerationPlan, brand: Brand, persona: Persona) -> GeneratedDraft:
        tpl_ver, tpl_body = resolve_prompt_template(self.db, "draft_generation")
        self.last_template_version = tpl_ver
        kwargs = {"system_prompt_override": tpl_body} if isinstance(self.primary, OpenAICompatibleLLMProvider) else {}
        draft, elapsed_ms = self._run_with_fallback("generate_draft", plan, brand, persona, **kwargs)
        p_tok = estimate_tokens(plan.topic + (brand.core_message or "") + (persona.backstory or "")) + 320
        c_tok = estimate_tokens(draft.body) + 120
        record_llm_usage(
            self.db,
            route=self.route,
            operation="generate_draft",
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            latency_ms=elapsed_ms,
            prompt_template_version=tpl_ver,
        )
        return draft

    def rewrite_reduce_ai_flavor(
        self,
        draft: GeneratedDraft,
        plan: GenerationPlan,
        brand: Brand,
        persona: Persona,
        flagged_phrases: list[str],
    ) -> GeneratedDraft:
        res, elapsed_ms = self._run_with_fallback(
            "rewrite_reduce_ai_flavor", draft, plan, brand, persona, flagged_phrases
        )
        record_llm_usage(
            self.db,
            route=self.route,
            operation="rewrite_ai_flavor",
            prompt_tokens=estimate_tokens(draft.body) + 200,
            completion_tokens=estimate_tokens(res.body) + 80,
            latency_ms=elapsed_ms,
            prompt_template_version=self.last_template_version,
        )
        return res

    def verify_element_grounding(self, draft: GeneratedDraft, plan: GenerationPlan) -> dict[str, str | None]:
        return self.primary.verify_element_grounding(draft, plan)

    def humanize_draft(
        self,
        draft: GeneratedDraft,
        plan: GenerationPlan,
        brand: Brand,
        persona: Persona,
    ) -> tuple[GeneratedDraft, bool]:
        res, elapsed_ms = self._run_with_fallback("humanize_draft", draft, plan, brand, persona)
        if res[1]:
            record_llm_usage(
                self.db,
                route=self.route,
                operation="humanize_draft",
                prompt_tokens=estimate_tokens(draft.body) + 180,
                completion_tokens=estimate_tokens(res[0].body) + 60,
                latency_ms=elapsed_ms,
                prompt_template_version=self.last_template_version,
            )
        return res

    def check_semantic_contradictions(
        self,
        draft_body: str,
        memories: list[dict[str, Any]],
    ) -> list[dict[str, str]]:
        return self.primary.check_semantic_contradictions(draft_body, memories)

    def regenerate_part(
        self,
        *,
        body: str,
        asset_payload: dict[str, Any] | None,
        scope: str,
        instruction: str,
        brand: Brand,
        persona: Persona,
    ) -> tuple[str, dict[str, Any] | None]:
        res, elapsed_ms = self._run_with_fallback(
            "regenerate_part",
            body=body,
            asset_payload=asset_payload,
            scope=scope,
            instruction=instruction,
            brand=brand,
            persona=persona,
        )
        record_llm_usage(
            self.db,
            route=self.route,
            operation="regenerate_part",
            prompt_tokens=estimate_tokens(body + instruction) + 180,
            completion_tokens=estimate_tokens(res[0]) + 80,
            latency_ms=elapsed_ms,
        )
        return res

    def draft_comment_reply(
        self,
        *,
        post_body: str,
        comment_text: str,
        is_skepticism: bool,
        asking_where_met: bool,
        comment_angles: list[str],
        brand: Brand | None,
        persona: Persona | None,
    ) -> str:
        res, elapsed_ms = self._run_with_fallback(
            "draft_comment_reply",
            post_body=post_body,
            comment_text=comment_text,
            is_skepticism=is_skepticism,
            asking_where_met=asking_where_met,
            comment_angles=comment_angles,
            brand=brand,
            persona=persona,
        )
        record_llm_usage(
            self.db,
            route=self.route,
            operation="draft_comment_reply",
            prompt_tokens=estimate_tokens(post_body + comment_text) + 120,
            completion_tokens=estimate_tokens(res) + 30,
            latency_ms=elapsed_ms,
        )
        return res
