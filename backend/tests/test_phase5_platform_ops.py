"""Phase 5 Platform Operations, Global Kill Switch, Support Access Grants, Compliance & Observability Tests."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from sqlalchemy import select

from app.core.config import settings
from app.core.observability import (
    JsonLogFormatter,
    SecretRedactingFilter,
    ctx_request_id,
    ctx_tenant_id,
    redact_secrets,
)
from app.core.security import hash_password, reset_rate_limits
from app.core.tenancy import clear_session_tenant, tenant_context
from app.models.account import Account
from app.models.audit import AuditLog
from app.models.candidate import Candidate
from app.models.publish import PublishTask
from app.models.tenancy import Membership, Organization, Workspace
from app.models.user import User
from app.services.scheduler import enqueue_due_publish_tasks
from app.services.seed_loader import load_brand_from_json, load_persona_from_json, load_seed_cases


def _enable_auth(monkeypatch) -> None:
    reset_rate_limits()
    monkeypatch.setattr(settings, "api_auth_enabled", True)
    monkeypatch.setattr(settings, "api_admin_username", "boot_p5")
    monkeypatch.setattr(settings, "api_admin_password", "BootP5Pass_2026!@#")
    monkeypatch.setattr(settings, "api_session_secret", "phase5-ops-test-secret-32chars!!")
    monkeypatch.setattr(settings, "platform_admin_secret", "plat_super_secret_key_2026")
    monkeypatch.setattr(settings, "platform_admin_allowed_ips", "")


def test_platform_ops_auth_ip_allowlist_and_tenant_metadata_only(client, db_session, monkeypatch):
    """§2.12: Platform Ops enforces dedicated secret + optional IP allowlist and exposes metadata only."""
    _enable_auth(monkeypatch)

    # 1. Missing secret config -> 503
    monkeypatch.setattr(settings, "platform_admin_secret", "")
    assert client.get("/api/v1/platform/overview").status_code == 503

    # 2. Invalid key -> 401
    monkeypatch.setattr(settings, "platform_admin_secret", "plat_super_secret_key_2026")
    assert client.get("/api/v1/platform/overview", headers={"X-Platform-Admin-Key": "wrong"}).status_code == 401

    # 3. IP allowlist blocks non-matching client IP -> 403
    monkeypatch.setattr(settings, "platform_admin_allowed_ips", "10.0.0.1")
    assert (
        client.get(
            "/api/v1/platform/overview",
            headers={"X-Platform-Admin-Key": "plat_super_secret_key_2026"},
        ).status_code
        == 403
    )

    # 4. Valid key with open/matching allowlist returns overview + tenant metadata (zero private content/tokens)
    monkeypatch.setattr(settings, "platform_admin_allowed_ips", "")
    r_reg = client.post(
        "/api/v1/auth/register",
        json={
            "username": "p5_tenant_owner",
            "display_name": "P5 Owner",
            "password": "P5OwnerPass_2026!@#",
            "organization_name": "P5 Tenant Corp",
            "brand_name": "P5Brand",
        },
    )
    assert r_reg.status_code == 201
    tid = r_reg.json()["tenant_id"]

    r_ov = client.get(
        "/api/v1/platform/overview",
        headers={"X-Platform-Admin-Key": "plat_super_secret_key_2026"},
    )
    assert r_ov.status_code == 200, r_ov.text
    assert r_ov.json()["organizations_count"] >= 1
    assert r_ov.json()["kill_switch"]["enabled"] is False

    r_tenants = client.get(
        "/api/v1/platform/tenants",
        headers={"X-Platform-Admin-Key": "plat_super_secret_key_2026"},
    )
    assert r_tenants.status_code == 200
    assert any(t["id"] == tid and t["name"] == "P5 Tenant Corp" for t in r_tenants.json())

    # Feature flags toggle
    r_ff = client.put(
        "/api/v1/platform/feature-flags",
        json={"flags": {"byok_llm": False}},
        headers={"X-Platform-Admin-Key": "plat_super_secret_key_2026"},
    )
    assert r_ff.status_code == 200
    assert r_ff.json()["flags"]["byok_llm"] is False


def test_global_publish_kill_switch_halts_publish_and_scheduler(client, db_session, monkeypatch):
    """§2.12: Turning ON global publish kill switch immediately blocks publish execution & scheduler enqueue."""
    _enable_auth(monkeypatch)
    monkeypatch.setattr(settings, "api_auth_enabled", False)
    load_brand_from_json(db_session)
    load_persona_from_json(db_session)
    load_seed_cases(db_session)

    acct = db_session.scalar(select(Account))
    assert acct is not None
    cand = Candidate(
        account_id=acct.id,
        genre="short-story",
        post_type="日常贴",
        body="Testing global emergency kill switch.",
        review_status="APPROVED",
    )
    db_session.add(cand)
    db_session.flush()
    task = PublishTask(
        candidate_id=cand.id,
        account_id=acct.id,
        scheduled_at=datetime.now(timezone.utc),
        status="SCHEDULED",
    )
    db_session.add(task)
    db_session.commit()

    # Enable global kill switch via Platform Ops API
    r_ks = client.put(
        "/api/v1/platform/kill-switch",
        json={"enabled": True, "reason": "Meta API global incident"},
        headers={"X-Platform-Admin-Key": "plat_super_secret_key_2026"},
    )
    assert r_ks.status_code == 200
    assert r_ks.json()["enabled"] is True

    # Manual publish execute MUST be blocked with 422
    r_pub_blocked = client.post(f"/api/v1/publish/tasks/{task.id}/execute")
    assert r_pub_blocked.status_code == 422
    assert "全局发布急停" in r_pub_blocked.text

    # Scheduler enqueue MUST halt cleanly
    sched_res = enqueue_due_publish_tasks(db_session)
    assert sched_res.get("halted_by_kill_switch") == 1
    assert sched_res["enqueued"] == 0

    # Disable kill switch -> publish immediately resumes
    assert (
        client.put(
            "/api/v1/platform/kill-switch",
            json={"enabled": False, "reason": "Resolved"},
            headers={"X-Platform-Admin-Key": "plat_super_secret_key_2026"},
        ).status_code
        == 200
    )
    r_pub_ok = client.post(f"/api/v1/publish/tasks/{task.id}/execute")
    assert r_pub_ok.status_code == 200
    assert r_pub_ok.json()["status"] == "PUBLISHED"


def test_support_access_grant_24h_and_dual_audit_trail(client, db_session, monkeypatch):
    """§2.5.4 #6: Platform support cannot access tenant data without an active tenant grant; visits logged in tenant audit_logs."""
    _enable_auth(monkeypatch)
    r_reg = client.post(
        "/api/v1/auth/register",
        json={
            "username": "grant_owner",
            "display_name": "Grant Owner",
            "password": "GrantPass_2026!@#",
            "organization_name": "Grant Org",
            "brand_name": "GrantBrand",
        },
    )
    assert r_reg.status_code == 201
    tid = r_reg.json()["tenant_id"]

    staff_headers = {
        "X-Platform-Admin-Key": "plat_super_secret_key_2026",
        "X-Platform-Staff-Email": "alice.support@platform.io",
    }

    # 1. Without grant -> 403 Forbidden
    assert client.get(f"/api/v1/platform/tenants/{tid}/support-access", headers=staff_headers).status_code == 403

    # 2. Tenant Owner grants 24h access
    r_gr = client.post(
        "/api/v1/organization/support-grants",
        json={"support_staff_email": "alice.support@platform.io", "reason": "Investigate publish error", "duration_hours": 24},
    )
    assert r_gr.status_code == 201, r_gr.text
    grant_id = r_gr.json()["id"]

    # 3. Platform support verifies grant -> receives impersonation_banner & dual audit log written to tenant
    r_vis = client.get(f"/api/v1/platform/tenants/{tid}/support-access", headers=staff_headers)
    assert r_vis.status_code == 200, r_vis.text
    assert r_vis.json()["granted"] is True
    assert "平台客服代操作模式" in r_vis.json()["impersonation_banner"]

    # Tenant sees platform_staff visit in their own audit_logs!
    r_aud = client.get("/api/v1/audit/events?action=platform.support_access")
    assert r_aud.status_code == 200
    assert len(r_aud.json()) == 1
    assert r_aud.json()[0]["actor_type"] == "platform_staff"
    assert r_aud.json()[0]["actor_username"] == "alice.support@platform.io"

    # 4. Tenant revokes grant -> immediate 403
    assert client.delete(f"/api/v1/organization/support-grants/{grant_id}").status_code == 200
    assert client.get(f"/api/v1/platform/tenants/{tid}/support-access", headers=staff_headers).status_code == 403


def test_tenant_data_export_and_owner_only_organization_deletion(client, db_session, monkeypatch):
    """M4 Compliance: Full workspace data export (tokens redacted) + Owner-only organization deletion wipes secrets & sessions."""
    _enable_auth(monkeypatch)
    r_reg = client.post(
        "/api/v1/auth/register",
        json={
            "username": "comp_owner",
            "display_name": "Comp Owner",
            "password": "CompOwner_2026!@#",
            "organization_name": "Compliance Corp",
            "brand_name": "CompBrand",
        },
    )
    assert r_reg.status_code == 201
    tid = r_reg.json()["tenant_id"]
    wid = r_reg.json()["workspace_id"]
    brand_id = r_reg.json()["brand_id"]

    # Add an account with a secret token and an admin (non-owner) member
    secret_tok = "SUPER_SECRET_OAUTH_TOKEN_COMP_999"
    r_acc = client.post(
        "/api/v1/accounts",
        json={
            "handle": "@comp_acc",
            "display_name": "Comp Acc",
            "oauth_access_token": secret_tok,
            "verify_before_save": False,
            "brand_id": brand_id,
        },
    )
    assert r_acc.status_code == 201
    acc_id = r_acc.json()["id"]

    r_adm = client.post(
        "/api/v1/users",
        json={"username": "comp_admin", "display_name": "Comp Admin", "role": "admin", "password": "CompAdmin_2026!@#"},
    )
    assert r_adm.status_code == 201

    # 1. Data export returns full bundle WITHOUT leaking raw OAuth token
    r_exp = client.get("/api/v1/organization/data-export")
    assert r_exp.status_code == 200, r_exp.text
    assert r_exp.json()["organization"]["name"] == "Compliance Corp"
    assert len(r_exp.json()["accounts"]) == 1
    assert secret_tok not in r_exp.text

    # 2. Admin (non-owner) CANNOT delete organization -> 403 (missing org:delete)
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.post("/api/v1/auth/login", json={"username": "comp_admin", "password": "CompAdmin_2026!@#"}).status_code == 200
    assert client.delete("/api/v1/organization").status_code == 403

    # 3. Owner deletes organization -> org DELETED, account DISCONNECTED & token wiped, sessions revoked!
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.post("/api/v1/auth/login", json={"username": "comp_owner", "password": "CompOwner_2026!@#"}).status_code == 200
    r_del = client.delete("/api/v1/organization")
    assert r_del.status_code == 200, r_del.text
    assert r_del.json()["deleted"] is True
    assert r_del.json()["disconnected_accounts"] == 1

    clear_session_tenant(db_session)
    org_row = db_session.get(Organization, tid)
    acc_row = db_session.get(Account, acc_id)
    assert org_row is not None and org_row.status == "DELETED"
    assert acc_row is not None and acc_row.status == "DISCONNECTED" and acc_row.oauth_access_token == ""


def test_structured_json_logging_secret_redaction_request_id_and_prometheus_metrics(client, monkeypatch):
    """§2.13: Global secret-redacting log filter, JSON formatter with request_id/tenant_id, X-Request-ID header, Prometheus /metrics."""
    _enable_auth(monkeypatch)

    # 1. Secret redaction covers access_token, Bearer, sk-, thk_, whsec_, inv_
    raw_msg = (
        "Failed call access_token=tok_abc123 Authorization: Bearer eyJhbGciOiJIUzI1 "
        "openai=sk-proj1234567890 key=thk_abcdef123456 wh=whsec_9988776655 inv=inv_xyz123456789"
    )
    cleaned = redact_secrets(raw_msg)
    for leaked in ("tok_abc123", "eyJhbGciOiJIUzI1", "sk-proj1234567890", "thk_abcdef123456", "whsec_9988776655", "inv_xyz123456789"):
        assert leaked not in cleaned

    # 2. Filter + JsonLogFormatter emit valid redacted JSON with correlation fields
    tok_r = ctx_request_id.set("req_test_777")
    tok_t = ctx_tenant_id.set("org_obs")
    try:
        record = logging.LogRecord(
            name="threads.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="Calling API with %s",
            args=("Bearer secret_bearer_token_999",),
            exc_info=None,
        )
        assert SecretRedactingFilter().filter(record) is True
        formatted = JsonLogFormatter().format(record)
        parsed = json.loads(formatted)
        assert parsed["request_id"] == "req_test_777"
        assert parsed["tenant_id"] == "org_obs"
        assert "secret_bearer_token_999" not in parsed["message"]
    finally:
        ctx_request_id.reset(tok_r)
        ctx_tenant_id.reset(tok_t)

    # 3. API attaches X-Request-ID header & Prometheus /platform/metrics exports live counters/gauges
    r_h = client.get("/health")
    assert r_h.status_code == 200
    assert r_h.headers.get("x-request-id", "").startswith("req_")

    r_m = client.get(
        "/api/v1/platform/metrics",
        headers={"X-Platform-Admin-Key": "plat_super_secret_key_2026"},
    )
    assert r_m.status_code == 200
    assert "threads_http_requests_total" in r_m.text
    assert "threads_jobs_queued" in r_m.text
    assert "threads_global_kill_switch_enabled" in r_m.text
