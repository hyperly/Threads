"""Phase 4 Commercialization Tests (§2.8, §2.9, §2.11, M3 acceptance):
- Self-service tenant signup -> onboarding -> first post (zero Duet hardcoding)
- Multi-provider LLM Gateway: BYOK, token/USD metering, daily/monthly budget guard, versioned prompt templates
- Meta App Review compliance: Deauthorize & Data Deletion signed_request callbacks + Enterprise BYO Meta App + DB OAuthState
- Stripe HMAC-SHA256 webhook verification & subscription lifecycle + 4-tier commercial catalog
- Brand-agnostic system prompt verification (zero Duet/Match Quiz leakage)
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from datetime import date, datetime, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.core.config import settings
from app.core.security import reset_rate_limits
from app.core.tenancy import clear_session_tenant, tenant_context
from app.models.account import Account
from app.models.audit import AuditLog
from app.models.brand import Brand
from app.models.case import CaseElement, ReferenceCase
from app.models.commercial import UsageRecord
from app.models.jobs import OutboxEvent
from app.models.market import MetaAppConfig
from app.models.memory_engage import PostComment
from app.models.publish import PublishTask
from app.models.tenancy import OAuthState
from app.schemas.generation import GenerationPlan
from app.services.billing import enforce_workspace_quota
from app.services.llm_gateway import enforce_llm_budget, resolve_prompt_template, resolve_tenant_llm_route
from app.services.llm_provider import OpenAICompatibleLLMProvider


def _enable_auth(monkeypatch) -> None:
    reset_rate_limits()
    monkeypatch.setattr(settings, "api_auth_enabled", True)
    monkeypatch.setattr(settings, "api_admin_username", "boot_p4")
    monkeypatch.setattr(settings, "api_admin_password", "BootP4Pass_2026!@#")
    monkeypatch.setattr(settings, "api_session_secret", "phase4-commercial-secret-32chars!")
    monkeypatch.setattr(settings, "threads_publish_dry_run", True)


def _make_meta_signed_request(payload: dict, secret: str) -> str:
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    payload_b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).digest()
    sig_b64 = base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
    return f"{sig_b64}.{payload_b64}"


def _make_stripe_signature(raw_body: bytes, secret: str, ts: int | None = None) -> str:
    t = int(ts if ts is not None else time.time())
    signed = f"{t}.".encode("utf-8") + raw_body
    v1 = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
    return f"t={t},v1={v1}"


def test_self_register_to_first_post_zero_duet_hardcoding_e2e(client, db_session, monkeypatch):
    """M3 acceptance: brand-new customer self-registers, configures persona/account, generates, approves & publishes first post."""
    _enable_auth(monkeypatch)

    # Seed one platform-public reference case (tenant_id=NULL) so new tenant can immediately generate
    clear_session_tenant(db_session)
    pub = ReferenceCase(
        case_id="TH-PUB-COF-01",
        code="TH-PUB-COF-01",
        tenant_id=None,
        workspace_id=None,
        title_zh="咖啡日常共鸣故事",
        url="https://www.threads.net/@coffee/post/1",
        author="@coffee",
        post_date=date(2026, 2, 1),
        human_confirmation="已确认",
        status="ADMITTED",
        source={"first_post": "ordered an iced oat latte and ended up talking to the barista for twenty minutes."},
        assessment={"hook": {"human_grade": "好"}, "adaptation": {"human_grade": "好"}},
        form="短故事",
        valence="正向",
        usage_scope="主体",
        insertion="允许",
    )
    db_session.add(pub)
    db_session.flush()
    db_session.add(
        CaseElement(
            element_id="TH-PUB-COF-01-E1",
            case_id=pub.case_id,
            tenant_id=None,
            workspace_id=None,
            role="开头钩子",
            mechanism="直接切入日常小场景",
            pattern="动作开头+微情绪收尾",
            evidence="首帖全文",
        )
    )
    db_session.commit()

    # 1. Self-register new SaaS tenant (MatchaCraft — zero Duet involvement!)
    r_reg = client.post(
        "/api/v1/auth/register",
        json={
            "username": "matcha_founder",
            "display_name": "Matcha Founder",
            "password": "MatchaPass_2026!@#",
            "organization_name": "MatchaCraft Studio",
            "brand_name": "MatchaCraft",
            "market": "US",
            "billing_email": "founder@matchacraft.co",
        },
    )
    assert r_reg.status_code == 201, r_reg.text
    reg = r_reg.json()
    assert reg["plan_key"] == "trial"
    assert reg["role"] == "owner"
    brand_id = reg["brand_id"]

    # Check onboarding: step 1 done, next is persona_ready
    ob1 = client.get("/api/v1/onboarding/status").json()
    assert ob1["brand_ready"] is True
    assert ob1["completed_steps"] == 1
    assert ob1["next_step"] == "persona_ready"

    # 2. Connect Threads account & create persona
    r_acc = client.post(
        "/api/v1/accounts",
        json={
            "handle": "@matchacraft_ny",
            "display_name": "MatchaCraft NY",
            "oauth_access_token": "tok_matcha_1234567890",
            "verify_before_save": False,
            "brand_id": brand_id,
        },
    )
    assert r_acc.status_code == 201, r_acc.text
    acct_id = r_acc.json()["id"]

    r_per = client.post(
        "/api/v1/personas",
        json={
            "persona_id": "matcha_barista",
            "display_name": "Matcha Barista",
            "brand_id": brand_id,
            "account_id": acct_id,
        },
    )
    assert r_per.status_code == 201, r_per.text

    # 3. Generate plan + execute (metered by LLM Gateway!)
    r_plan = client.post(
        "/api/v1/generations/plan",
        json={
            "brand_id": brand_id,
            "persona_key": "matcha_barista",
            "genre": "short-story",
            "topic": "morning ceremonial matcha ritual",
            "want_pr": False,
        },
    )
    assert r_plan.status_code == 200, r_plan.text
    r_exec = client.post(
        "/api/v1/generations/execute",
        json={"plan": r_plan.json(), "render_asset": False, "persist": True},
    )
    assert r_exec.status_code == 200, r_exec.text
    cand_id = r_exec.json()["candidate"]["id"]

    # Verify UsageRecord was recorded for this tenant!
    r_usage = client.get("/api/v1/llm-gateway/usage")
    assert r_usage.status_code == 200
    assert r_usage.json()["total_requests"] >= 1
    assert r_usage.json()["total_tokens"] > 0

    # 4. Approve + schedule + execute first post (dry-run)
    r_app = client.post(f"/api/v1/candidates/{cand_id}/approve", json={"schedule_publish": True})
    assert r_app.status_code == 200, r_app.text
    task_id = r_app.json()["publish_task"]["id"]

    r_pub = client.post(f"/api/v1/publish/tasks/{task_id}/execute")
    assert r_pub.status_code == 200, r_pub.text
    assert r_pub.json()["status"] == "PUBLISHED"

    # 5. Onboarding reaches 4/4 completed!
    ob_done = client.get("/api/v1/onboarding/status").json()
    assert ob_done["completed_steps"] == 4
    assert ob_done["next_step"] == "completed"


def test_llm_gateway_byok_budget_enforcement_and_prompt_versioning(client, db_session, monkeypatch):
    """§2.9: Tenant BYOK secret is write-only & bypasses platform LLM quota; daily token cap enforces 402; prompts versioned."""
    _enable_auth(monkeypatch)
    r_reg = client.post(
        "/api/v1/auth/register",
        json={
            "username": "byok_owner",
            "display_name": "BYOK Owner",
            "password": "ByokPass_2026!@#",
            "organization_name": "US Enterprise Co",
            "brand_name": "EnterpriseBrand",
        },
    )
    assert r_reg.status_code == 201
    tid = r_reg.json()["tenant_id"]
    wid = r_reg.json()["workspace_id"]

    # Configure OpenAI US provider + BYOK key + daily token limit
    secret_key = "sk-byok-super-secret-key-999"
    r_cfg = client.put(
        "/api/v1/llm-gateway/config",
        json={
            "provider": "openai",
            "model": "gpt-4o-mini",
            "use_byok": True,
            "byok_api_key": secret_key,
            "daily_token_limit": 500,
            "monthly_budget_usd": 10.0,
        },
    )
    assert r_cfg.status_code == 200, r_cfg.text
    cfg_json = r_cfg.json()
    assert cfg_json["provider"] == "openai"
    assert cfg_json["use_byok"] is True
    assert cfg_json["byok_key_configured"] is True
    assert secret_key not in r_cfg.text

    # Audit log redacts BYOK key
    r_ev = client.get("/api/v1/audit/events?action=llm_gateway.update_config")
    assert r_ev.status_code == 200
    assert secret_key not in r_ev.text
    assert r_ev.json()[0]["after_data"]["api_key"] == "***CHANGED***"

    # BYOK bypasses platform llm_generations quota even if custom_llm_quota=1 and already used
    with tenant_context(db_session, tenant_id=tid, workspace_id=wid):
        enforce_workspace_quota(db_session, "llm_generations", increment=99999)

        # Daily token cap enforcement raises 402 once exceeded
        db_session.add(
            UsageRecord(
                tenant_id=tid,
                workspace_id=wid,
                provider="openai",
                model="gpt-4o-mini",
                operation="generate_draft",
                prompt_tokens=400,
                completion_tokens=200,
                total_tokens=600,
                estimated_cost_usd=0.01,
                used_byok=True,
            )
        )
        db_session.commit()
        route = resolve_tenant_llm_route(db_session, tid)
        with pytest.raises(HTTPException) as exc_info:
            enforce_llm_budget(db_session, route, tenant_id=tid)
        assert exc_info.value.status_code == 402

    # Prompt template versioning auto-increments v1 -> v2
    r_t1 = client.post(
        "/api/v1/prompt-templates",
        json={"key": "draft_generation", "body": "Custom v1 system prompt for enterprise brand writing."},
    )
    assert r_t1.status_code == 201 and r_t1.json()["version"] == 1
    r_t2 = client.post(
        "/api/v1/prompt-templates",
        json={"key": "draft_generation", "body": "Custom v2 system prompt with sharper Threads hook rules."},
    )
    assert r_t2.status_code == 201 and r_t2.json()["version"] == 2

    with tenant_context(db_session, tenant_id=tid, workspace_id=wid):
        ver_label, body = resolve_prompt_template(db_session, "draft_generation")
        assert ver_label == "draft_generation:v2"
        assert "v2" in (body or "")


def test_meta_deauthorize_and_data_deletion_callbacks_with_signed_request(client, db_session, monkeypatch):
    """§2.8: Meta Deauthorize & Data Deletion webhooks verify HMAC-SHA256 signed_request, disconnect & scrub PII."""
    _enable_auth(monkeypatch)
    app_secret = "meta_app_secret_2026_xyz"
    clear_session_tenant(db_session)
    db_session.add(
        MetaAppConfig(
            id="default",
            app_name="SaaS Threads App",
            threads_app_id="123456789",
            threads_app_secret=app_secret,
            redirect_uri="https://api.example.com/api/v1/oauth/threads/callback",
        )
    )
    acc = Account(
        tenant_id="org_m",
        workspace_id="ws_m",
        handle="@meta_user",
        threads_user_id="th_meta_42",
        display_name="Meta User",
        oauth_access_token="live_secret_token_42",
        status="ACTIVE",
    )
    db_session.add(acc)
    db_session.flush()
    task = PublishTask(
        tenant_id="org_m",
        workspace_id="ws_m",
        account_id=acc.id,
        scheduled_at=datetime.now(timezone.utc),
        status="PUBLISHED",
        threads_post_id="p_42",
    )
    db_session.add(task)
    db_session.flush()
    cmt = PostComment(
        tenant_id="org_m",
        workspace_id="ws_m",
        publish_task_id=task.id,
        account_id=acc.id,
        threads_post_id="p_42",
        threads_comment_id="c_42",
        author_username="@real_person",
        comment_text="Personal comment text",
        status="PENDING",
    )
    db_session.add(cmt)
    db_session.commit()

    # 1. Invalid signature rejected with 400
    assert client.post("/api/v1/oauth/threads/deauthorize", data={"signed_request": "bad.sig"}).status_code == 400

    # 2. Valid Deauthorize callback disconnects account & wipes token
    sr = _make_meta_signed_request({"user_id": "th_meta_42", "algorithm": "HMAC-SHA256"}, app_secret)
    r_deauth = client.post("/api/v1/oauth/threads/deauthorize", data={"signed_request": sr})
    assert r_deauth.status_code == 200, r_deauth.text
    assert r_deauth.json()["disconnected_accounts"] == 1
    db_session.refresh(acc)
    assert acc.status == "DISCONNECTED"
    assert acc.oauth_access_token == ""

    # 3. Valid Data Deletion callback scrubs comments & returns verifiable status URL + confirmation_code
    r_del = client.post("/api/v1/oauth/threads/data-deletion", data={"signed_request": sr})
    assert r_del.status_code == 200, r_del.text
    code = r_del.json()["confirmation_code"]
    assert code.startswith("del_")
    assert code in r_del.json()["url"]

    db_session.refresh(cmt)
    assert cmt.author_username == "[deleted]"

    r_status = client.get(f"/api/v1/oauth/threads/data-deletion/{code}")
    assert r_status.status_code == 200
    assert r_status.json()["status"] == "COMPLETED"


def test_enterprise_byo_meta_app_and_db_persisted_oauth_state(client, db_session, monkeypatch):
    """§2.8: Enterprise BYO Meta App overrides platform credentials and OAuth /start persists state in DB `oauth_states`."""
    _enable_auth(monkeypatch)
    r_reg = client.post(
        "/api/v1/auth/register",
        json={
            "username": "ent_oauth_owner",
            "display_name": "Ent Owner",
            "password": "EntOauth_2026!@#",
            "organization_name": "Enterprise OAuth Inc",
            "brand_name": "EntBrand",
        },
    )
    assert r_reg.status_code == 201

    secret_val = "byo_meta_secret_987654"
    r_put = client.put(
        "/api/v1/oauth/threads/tenant-app",
        json={
            "app_name": "Ent Custom Threads App",
            "threads_app_id": "9988776655",
            "threads_app_secret": secret_val,
            "redirect_uri": "https://ent.example.com/api/v1/oauth/threads/callback",
            "is_active": True,
        },
    )
    assert r_put.status_code == 200, r_put.text
    assert r_put.json()["secret_configured"] is True
    assert secret_val not in r_put.text

    # Preflight reads BYO Meta App
    r_pre = client.get("/api/v1/oauth/threads/status")
    assert r_pre.status_code == 200
    assert r_pre.json()["app_name"] == "Ent Custom Threads App"
    assert r_pre.json()["ready_for_live_oauth"] is True

    # Starting OAuth persists state in `oauth_states` table (multi-replica safe)
    r_start = client.post("/api/v1/oauth/threads/start", json={"role": "日常号"})
    assert r_start.status_code == 200, r_start.text
    assert "client_id=9988776655" in r_start.json()["authorize_url"]
    persisted_state = db_session.scalar(select(OAuthState).execution_options(skip_tenant_filter=True))
    assert persisted_state is not None


def test_stripe_webhook_signature_and_subscription_lifecycle(client, db_session, monkeypatch):
    """§2.11: Stripe webhook verifies HMAC-SHA256 signature and updates WorkspaceSubscription + OutboxEvent."""
    _enable_auth(monkeypatch)
    wh_secret = "whsec_test_stripe_secret_2026"
    monkeypatch.setattr(settings, "stripe_webhook_secret", wh_secret)

    r_reg = client.post(
        "/api/v1/auth/register",
        json={
            "username": "stripe_owner",
            "display_name": "Stripe Owner",
            "password": "StripePass_2026!@#",
            "organization_name": "Stripe SaaS Org",
            "brand_name": "StripeBrand",
        },
    )
    assert r_reg.status_code == 201
    tid = r_reg.json()["tenant_id"]
    wid = r_reg.json()["workspace_id"]

    # Tiers endpoint lists all 4 commercial tiers (Trial, Pro, Business, Enterprise)
    tiers = client.get("/api/v1/billing/tiers").json()["tiers"]
    assert [t["plan_key"] for t in tiers] == ["trial", "pro", "business", "enterprise"]

    # Bad signature rejected with 400
    evt_payload = {
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "status": "complete",
                "metadata": {"tenant_id": tid, "workspace_id": wid, "plan_key": "business"},
            }
        },
    }
    raw_bytes = json.dumps(evt_payload).encode("utf-8")
    assert client.post("/api/v1/billing/webhooks/stripe", content=raw_bytes, headers={"Stripe-Signature": "t=1,v1=bad"}).status_code == 400

    # Valid signature upgrades workspace subscription to 'business' ACTIVE
    sig = _make_stripe_signature(raw_bytes, wh_secret)
    r_ok = client.post("/api/v1/billing/webhooks/stripe", content=raw_bytes, headers={"Stripe-Signature": sig})
    assert r_ok.status_code == 200, r_ok.text
    assert r_ok.json()["plan_key"] == "business"
    assert r_ok.json()["status"] == "ACTIVE"

    assert client.get("/api/v1/billing/summary").json()["subscription"]["plan_key"] == "business"

    # Payment failed -> PAST_DUE
    fail_bytes = json.dumps(
        {
            "type": "invoice.payment_failed",
            "data": {"object": {"metadata": {"tenant_id": tid, "workspace_id": wid}}},
        }
    ).encode("utf-8")
    r_fail = client.post(
        "/api/v1/billing/webhooks/stripe",
        content=fail_bytes,
        headers={"Stripe-Signature": _make_stripe_signature(fail_bytes, wh_secret)},
    )
    assert r_fail.status_code == 200
    assert r_fail.json()["status"] == "PAST_DUE"

    # Outbox event recorded
    ev = db_session.scalar(
        select(OutboxEvent)
        .where(OutboxEvent.event_type == "billing.checkout.session.completed")
        .execution_options(skip_tenant_filter=True)
    )
    assert ev is not None


def test_brand_agnostic_system_prompt_has_zero_duet_hardcoding():
    """§2.9: OpenAICompatibleLLMProvider system prompt dynamically injects brand config with zero hardcoded Duet/Match Quiz text."""
    from app.models.account import Persona

    captured: dict[str, str] = {}

    class _CapturingProvider(OpenAICompatibleLLMProvider):
        def _call_json(self, system_prompt: str, user_prompt: str) -> dict:
            captured["system_prompt"] = system_prompt
            return {
                "body": "morning matcha hit differently today.",
                "asset_payload": None,
                "embed_carrier": "无",
                "fit_point": None,
                "references": [],
                "is_concept": False,
                "needs_product_check": False,
                "downgrade_reason": None,
                "comment_angles": ["a", "b", "c"],
            }

    brand = Brand(
        brand_id="matcha-us",
        slug="matcha-us",
        name="MatchaCraft",
        forbidden_competitors=["Starbucks", "Blue Bottle"],
        forbidden_source_patterns=["the drink from MatchaCraft"],
        donts=["Never claim medical cures"],
    )
    persona = Persona(persona_key="barista", name="Barista")
    plan = GenerationPlan(
        plan_id="p1",
        brand_id="matcha-us",
        persona_id="per1",
        persona_key="barista",
        account_id=None,
        genre="short-story",
        topic="morning matcha",
        skeleton_case_id="TH-1",
        skeleton_usage_scope="主体",
        skeleton_valence="正向",
        skeleton_insertion="允许",
        post_type="日常贴",
        embed_carrier="无",
        fit_point=None,
        is_concept=False,
        weekly_pr_cap=3,
        weekly_pr_used=0,
        elements=[],
        inherited_constraints=[],
    )
    prov = _CapturingProvider(api_key="test", base_url="https://api.example.com/v1", model="gpt-4o-mini")
    prov.generate_draft(plan, brand, persona)

    sp = captured["system_prompt"]
    assert "Duet" not in sp
    assert "Match Quiz" not in sp
    assert "Hinge" not in sp
    assert "MatchaCraft" in sp
    assert "Starbucks" in sp
    assert "Never claim medical cures" in sp
