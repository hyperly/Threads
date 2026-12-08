"""LLM Gateway routing, BYOK secret configuration, usage metering, and Prompt Template versioning endpoints (§2.9)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import AuthUser, require_auth, require_permissions
from app.models.commercial import PromptTemplate, TenantLlmConfig, UsageRecord
from app.services.audit_service import record_audit_event
from app.services.llm_gateway import PROVIDER_DEFAULTS, resolve_tenant_llm_route

router = APIRouter(tags=["llm-gateway-and-prompts"])


class LlmConfigOut(BaseModel):
    provider: str
    model: str
    base_url: str
    fallback_provider: str | None = None
    fallback_model: str | None = None
    use_byok: bool
    byok_key_configured: bool
    daily_token_limit: int | None = None
    monthly_budget_usd: float | None = None
    available_providers: dict[str, dict] = Field(default_factory=dict)


class LlmConfigUpdateRequest(BaseModel):
    provider: Literal["deepseek", "openai", "anthropic", "azure", "mock"]
    model: str = Field(..., min_length=1, max_length=128)
    base_url: str = Field(default="", max_length=512)
    fallback_provider: Literal["deepseek", "openai", "anthropic", "azure", "mock"] | None = None
    fallback_model: str | None = Field(default=None, max_length=128)
    use_byok: bool = False
    byok_api_key: str | None = Field(default=None, max_length=512)
    daily_token_limit: int | None = Field(default=None, ge=100, le=100_000_000)
    monthly_budget_usd: float | None = Field(default=None, ge=0.01, le=100_000.0)


class PromptTemplateCreateRequest(BaseModel):
    key: str = Field(..., min_length=2, max_length=64, pattern=r"^[a-z0-9_\-]+$")
    body: str = Field(..., min_length=20, max_length=12000)
    description: str = Field(default="", max_length=256)
    is_active: bool = True


class PromptTemplateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    tenant_id: str | None = None
    key: str
    version: int
    body: str
    description: str
    is_active: bool
    created_by: str
    created_at: datetime


@router.get("/llm-gateway/config", response_model=LlmConfigOut)
def get_llm_gateway_config(
    user: AuthUser = Depends(require_auth),
    db: Session = Depends(get_db),
) -> LlmConfigOut:
    """查看当前租户 LLM 供应商路由、BYOK 状态（永不返回明文 Key）与预算上限。"""
    route = resolve_tenant_llm_route(db, user.tenant_id)
    cfg = db.scalar(
        select(TenantLlmConfig)
        .where(TenantLlmConfig.tenant_id == user.tenant_id)
        .execution_options(skip_tenant_filter=True)
    )
    return LlmConfigOut(
        provider=route.provider,
        model=route.model,
        base_url=route.base_url,
        fallback_provider=route.fallback_provider,
        fallback_model=route.fallback_model,
        use_byok=route.use_byok,
        byok_key_configured=bool(cfg and (cfg.api_key_encrypted or "").strip()),
        daily_token_limit=route.daily_token_limit,
        monthly_budget_usd=route.monthly_budget_usd,
        available_providers=PROVIDER_DEFAULTS,
    )


@router.put("/llm-gateway/config", response_model=LlmConfigOut)
def upsert_llm_gateway_config(
    req: LlmConfigUpdateRequest,
    request: Request,
    admin: AuthUser = require_permissions("integration:manage"),
    db: Session = Depends(get_db),
) -> LlmConfigOut:
    """配置租户 LLM 供应商（含美区 OpenAI/Anthropic/Azure 合规路由）、企业 BYOK 加密密钥与日/月消费上限。"""
    cfg = db.scalar(
        select(TenantLlmConfig)
        .where(TenantLlmConfig.tenant_id == admin.tenant_id)
        .execution_options(skip_tenant_filter=True)
    )
    if cfg is None:
        cfg = TenantLlmConfig(tenant_id=admin.tenant_id)
        db.add(cfg)

    cfg.provider = req.provider
    cfg.model = req.model.strip()
    cfg.base_url = req.base_url.strip() or str(PROVIDER_DEFAULTS[req.provider]["base_url"])
    cfg.fallback_provider = req.fallback_provider
    cfg.fallback_model = req.fallback_model.strip() if req.fallback_model else None
    cfg.use_byok = req.use_byok
    if req.byok_api_key is not None and req.byok_api_key.strip():
        cfg.api_key_encrypted = req.byok_api_key.strip()
    cfg.daily_token_limit = req.daily_token_limit
    cfg.monthly_budget_usd = req.monthly_budget_usd
    cfg.updated_by = admin.username
    cfg.is_active = True

    record_audit_event(
        db,
        actor=admin,
        action="llm_gateway.update_config",
        resource_type="tenant_llm_config",
        resource_id=admin.tenant_id,
        summary=f"更新租户 LLM 网关路由：{cfg.provider}/{cfg.model}（BYOK={'开启' if cfg.use_byok else '关闭'}）",
        after={
            "provider": cfg.provider,
            "model": cfg.model,
            "use_byok": cfg.use_byok,
            "api_key": req.byok_api_key if req.byok_api_key else None,
            "daily_token_limit": cfg.daily_token_limit,
            "monthly_budget_usd": cfg.monthly_budget_usd,
        },
        request=request,
    )
    db.commit()
    return get_llm_gateway_config(user=admin, db=db)


@router.get("/llm-gateway/usage")
def get_llm_usage_summary(
    days: int = Query(default=30, ge=1, le=365),
    _user: AuthUser = require_permissions("analytics:read"),
    db: Session = Depends(get_db),
) -> dict:
    """按租户/工作区查询 LLM Token 消耗、预估美元费用、BYOK 占比与分模型明细。"""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = list(
        db.scalars(
            select(UsageRecord)
            .where(UsageRecord.created_at >= since)
            .order_by(UsageRecord.created_at.desc())
        ).all()
    )
    total_requests = len(rows)
    total_tokens = sum(r.total_tokens for r in rows)
    total_cost_usd = round(sum(r.estimated_cost_usd for r in rows), 6)
    byok_requests = sum(1 for r in rows if r.used_byok)

    by_provider: dict[str, dict] = {}
    for r in rows:
        bucket = by_provider.setdefault(
            f"{r.provider}/{r.model}",
            {"provider": r.provider, "model": r.model, "requests": 0, "tokens": 0, "cost_usd": 0.0},
        )
        bucket["requests"] += 1
        bucket["tokens"] += r.total_tokens
        bucket["cost_usd"] = round(bucket["cost_usd"] + r.estimated_cost_usd, 6)

    return {
        "window_days": days,
        "total_requests": total_requests,
        "total_tokens": total_tokens,
        "total_cost_usd": total_cost_usd,
        "byok_requests": byok_requests,
        "breakdown": list(by_provider.values()),
    }


@router.get("/prompt-templates", response_model=list[PromptTemplateOut])
def list_prompt_templates(
    key: str | None = Query(default=None),
    _user: AuthUser = Depends(require_auth),
    db: Session = Depends(get_db),
) -> list[PromptTemplate]:
    """查询当前工作区可见的提示词模板版本列表（含平台公共模板与租户自定义版本）。"""
    stmt = select(PromptTemplate).order_by(PromptTemplate.key.asc(), PromptTemplate.version.desc())
    if key:
        stmt = stmt.where(PromptTemplate.key == key.strip())
    return list(db.scalars(stmt).all())


@router.post("/prompt-templates", response_model=PromptTemplateOut, status_code=status.HTTP_201_CREATED)
def create_prompt_template_version(
    req: PromptTemplateCreateRequest,
    request: Request,
    actor: AuthUser = require_permissions("brand:write"),
    db: Session = Depends(get_db),
) -> PromptTemplate:
    """发布新的租户提示词模板版本（自动递增版本号，便于候选稿回放与 A/B 测试）。"""
    max_ver = int(
        db.scalar(
            select(func.coalesce(func.max(PromptTemplate.version), 0)).where(
                PromptTemplate.tenant_id == actor.tenant_id,
                PromptTemplate.key == req.key,
            )
        )
        or 0
    )
    tpl = PromptTemplate(
        tenant_id=actor.tenant_id,
        workspace_id=actor.workspace_id,
        key=req.key,
        version=max_ver + 1,
        body=req.body.strip(),
        description=req.description.strip(),
        is_active=req.is_active,
        created_by=actor.username,
    )
    db.add(tpl)
    db.flush()
    record_audit_event(
        db,
        actor=actor,
        action="prompt_template.create",
        resource_type="prompt_template",
        resource_id=tpl.id,
        summary=f"发布提示词模板 {tpl.key} v{tpl.version}",
        after={"key": tpl.key, "version": tpl.version, "is_active": tpl.is_active},
        request=request,
    )
    db.commit()
    db.refresh(tpl)
    return tpl
