"""Phase 1 Multi-Tenant & Multi-Workspace Isolation Test Suite (M1 acceptance)."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.core.security import hash_password, reset_rate_limits
from app.core.tenancy import (
    TENANT_PRIVATE_TABLES,
    TENANT_SHARED_OR_PRIVATE_TABLES,
    clear_session_tenant,
    generate_pg_rls_downgrade_sql,
    generate_pg_rls_upgrade_sql,
    tenant_context,
)
from app.models.account import Account, Persona
from app.models.brand import Brand
from app.models.candidate import Candidate
from app.models.case import ReferenceCase
from app.models.memory_engage import PostComment, PostMemory
from app.models.publish import PublishTask
from app.models.tenancy import Membership, Organization, Workspace
from app.models.user import User


def _provision_tenant(
    db,
    *,
    org_id: str,
    ws_id: str,
    username: str,
    password: str,
    role: str = "admin",
) -> tuple[Organization, Workspace, User]:
    org = Organization(id=org_id, name=f"Org {org_id}", slug=org_id, status="ACTIVE", dry_run_mode=True)
    ws = Workspace(id=ws_id, tenant_id=org_id, name=f"WS {ws_id}", slug=ws_id, status="ACTIVE")
    user = User(
        username=username,
        display_name=username,
        role=role,
        password_hash=hash_password(password),
        is_active=True,
    )
    db.add_all([org, ws, user])
    db.flush()
    db.add(
        Membership(
            tenant_id=org_id,
            workspace_id=ws_id,
            user_id=user.id,
            role="owner" if role == "admin" else role,
            status="ACTIVE",
        )
    )
    db.commit()
    db.refresh(user)
    return org, ws, user


def _enable_auth(monkeypatch) -> None:
    reset_rate_limits()
    monkeypatch.setattr(settings, "api_auth_enabled", True)
    monkeypatch.setattr(settings, "api_admin_username", "root_bootstrap")
    monkeypatch.setattr(settings, "api_admin_password", "Bootstrap_2026!@#")
    monkeypatch.setattr(settings, "api_session_secret", "mt-isolation-test-secret-32chars!")


def test_cross_tenant_read_write_delete_isolation(client, db_session, monkeypatch):
    """Tenant A & Tenant B can share identical slugs/handles without collision and have zero cross-tenant visibility."""
    _enable_auth(monkeypatch)
    _org_a, _ws_a, user_a = _provision_tenant(
        db_session, org_id="org_alpha", ws_id="ws_alpha", username="alpha_admin", password="AlphaPass_2026!@#"
    )
    _org_b, _ws_b, user_b = _provision_tenant(
        db_session, org_id="org_beta", ws_id="ws_beta", username="beta_admin", password="BetaPass_2026!@#"
    )

    # --- Tenant A creates full business dataset ---
    assert client.post("/api/v1/auth/login", json={"username": "alpha_admin", "password": "AlphaPass_2026!@#"}).status_code == 200
    me_a = client.get("/api/v1/auth/me").json()
    assert me_a["tenant_id"] == "org_alpha"
    assert me_a["workspace_id"] == "ws_alpha"

    r_ba = client.post("/api/v1/brands", json={"brand_id": "acme", "name": "Acme Alpha"})
    assert r_ba.status_code == 201, r_ba.text
    brand_a_id = r_ba.json()["brand_id"]

    r_ba_only = client.post("/api/v1/brands", json={"brand_id": "alpha-only", "name": "Alpha Secret Brand"})
    assert r_ba_only.status_code == 201, r_ba_only.text
    brand_a_secret_id = r_ba_only.json()["brand_id"]

    r_acca = client.post(
        "/api/v1/accounts",
        json={
            "handle": "@shared_handle",
            "display_name": "Alpha Account",
            "oauth_access_token": "tok_alpha_1234567890",
            "verify_before_save": False,
            "brand_id": brand_a_id,
        },
    )
    assert r_acca.status_code == 201, r_acca.text
    acct_a_id = r_acca.json()["id"]

    r_pa = client.post(
        "/api/v1/personas",
        json={
            "persona_id": "lead_voice",
            "display_name": "Alpha Voice",
            "brand_id": brand_a_id,
            "account_id": acct_a_id,
        },
    )
    assert r_pa.status_code == 201, r_pa.text
    persona_a_id = r_pa.json()["id"]

    # Seed candidate, publish task, memory, comment inside Tenant A context
    with tenant_context(db_session, tenant_id="org_alpha", workspace_id="ws_alpha"):
        cand_a = Candidate(
            account_id=acct_a_id,
            persona_id=persona_a_id,
            genre="short-story",
            post_type="日常贴",
            body="Alpha private draft",
            review_status="APPROVED",
        )
        db_session.add(cand_a)
        db_session.flush()
        task_a = PublishTask(
            candidate_id=cand_a.id,
            account_id=acct_a_id,
            idempotency_key="same-idem-key",
            scheduled_at=datetime.now(timezone.utc),
            status="SCHEDULED",
            threads_post_id="post_alpha_1",
        )
        db_session.add(task_a)
        db_session.flush()
        mem_a = PostMemory(account_id=acct_a_id, body="Alpha private memory")
        cmt_a = PostComment(
            publish_task_id=task_a.id,
            account_id=acct_a_id,
            threads_post_id="post_alpha_1",
            threads_comment_id="cmt_shared_1",
            author_username="@fan_a",
            comment_text="Alpha comment",
            status="PENDING",
        )
        db_session.add_all([mem_a, cmt_a])
        db_session.commit()
        task_a_id = task_a.id
        cmt_a_id = cmt_a.id

    r_key_a = client.post("/api/v1/api-keys", json={"name": "Alpha CI Key", "role": "admin"})
    assert r_key_a.status_code == 201, r_key_a.text
    key_a_id = r_key_a.json()["id"]

    assert client.put("/api/v1/billing/subscription", json={"plan_key": "enterprise"}).status_code == 200

    # --- Switch login to Tenant B ---
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.post("/api/v1/auth/login", json={"username": "beta_admin", "password": "BetaPass_2026!@#"}).status_code == 200
    me_b = client.get("/api/v1/auth/me").json()
    assert me_b["tenant_id"] == "org_beta"
    assert me_b["workspace_id"] == "ws_beta"

    # Tenant B can create identical brand slug, handle, and persona_key without conflict
    r_bb = client.post("/api/v1/brands", json={"brand_id": "acme", "name": "Acme Beta"})
    assert r_bb.status_code == 201, r_bb.text
    brand_b_id = r_bb.json()["brand_id"]
    assert brand_b_id != brand_a_id
    assert client.get("/api/v1/brands/acme").json()["name"] == "Acme Beta"

    r_accb = client.post(
        "/api/v1/accounts",
        json={
            "handle": "@shared_handle",
            "display_name": "Beta Account",
            "oauth_access_token": "tok_beta_1234567890",
            "verify_before_save": False,
            "brand_id": brand_b_id,
        },
    )
    assert r_accb.status_code == 201, r_accb.text

    r_pb = client.post(
        "/api/v1/personas",
        json={
            "persona_id": "lead_voice",
            "display_name": "Beta Voice",
            "brand_id": brand_b_id,
            "account_id": r_accb.json()["id"],
        },
    )
    assert r_pb.status_code == 201, r_pb.text

    # Zero cross-tenant leakage on reads, mutations, and deletes
    assert [b["name"] for b in client.get("/api/v1/brands").json()] == ["Acme Beta"]
    assert client.get(f"/api/v1/brands/{brand_a_id}").json()["name"] == "Acme Beta"  # resolves to Beta's own 'acme'
    assert client.get(f"/api/v1/brands/{brand_a_secret_id}").status_code == 404
    assert client.patch(f"/api/v1/brands/{brand_a_secret_id}", json={"name": "Hacked"}).status_code == 404

    assert [a["display_name"] for a in client.get("/api/v1/accounts").json()] == ["Beta Account"]
    assert client.patch(f"/api/v1/accounts/{acct_a_id}", json={"display_name": "Hacked"}).status_code == 404
    assert client.delete(f"/api/v1/accounts/{acct_a_id}").status_code == 404

    assert [p["name"] for p in client.get("/api/v1/personas").json()] == ["Beta Voice"]
    assert client.delete(f"/api/v1/personas/{persona_a_id}").status_code == 404

    assert client.get("/api/v1/publish/tasks").json() == []
    assert client.patch(f"/api/v1/publish/tasks/{task_a_id}", json={}).status_code == 404
    assert client.delete(f"/api/v1/publish/tasks/{task_a_id}").status_code == 404
    assert client.post(f"/api/v1/publish/tasks/{task_a_id}/execute").status_code == 404

    assert client.get("/api/v1/memory").json() == []
    assert client.get("/api/v1/engage/comments").json() == []
    assert client.post(f"/api/v1/engage/comments/{cmt_a_id}/ignore").status_code == 404

    assert [u["username"] for u in client.get("/api/v1/users").json()] == ["beta_admin"]
    assert client.patch(f"/api/v1/users/{user_a.id}", json={"display_name": "Hacked"}).status_code == 404
    assert client.delete(f"/api/v1/users/{user_a.id}").status_code == 404

    assert client.get("/api/v1/api-keys").json() == []
    assert client.delete(f"/api/v1/api-keys/{key_a_id}").status_code == 404

    # Tenant B has its own isolated subscription (still default 'pro', not Tenant A's 'enterprise')
    assert client.get("/api/v1/billing/summary").json()["subscription"]["plan_key"] == "pro"


def test_same_org_multi_workspace_isolation_and_switching(client, db_session, monkeypatch):
    """Within the SAME Organization, two client Workspaces are strictly isolated (fixes §2.3 tenant-only gap)."""
    _enable_auth(monkeypatch)
    org, ws1, agency_admin = _provision_tenant(
        db_session, org_id="org_agency", ws_id="ws_client_1", username="agency_boss", password="AgencyPass_2026!@#"
    )
    # Also create a member restricted ONLY to ws_client_1
    member_c1 = User(
        username="client1_only",
        display_name="Client 1 Ops",
        role="operator",
        password_hash=hash_password("Client1Pass_2026!@#"),
        is_active=True,
    )
    db_session.add(member_c1)
    db_session.flush()
    db_session.add(
        Membership(tenant_id=org.id, workspace_id=ws1.id, user_id=member_c1.id, role="editor", status="ACTIVE")
    )
    db_session.commit()

    # Login as agency_boss -> create brand in ws_client_1, then create ws_client_2
    assert client.post("/api/v1/auth/login", json={"username": "agency_boss", "password": "AgencyPass_2026!@#"}).status_code == 200
    assert client.post("/api/v1/brands", json={"brand_id": "client1-brand", "name": "Client One"}).status_code == 201

    r_ws2 = client.post("/api/v1/workspaces", json={"name": "Client Two WS", "slug": "client-two"})
    assert r_ws2.status_code == 201, r_ws2.text
    ws2_id = r_ws2.json()["id"]

    # Switch to ws_client_2 -> Client One's brand MUST NOT be visible!
    r_sw = client.post(f"/api/v1/workspaces/{ws2_id}/switch")
    assert r_sw.status_code == 200, r_sw.text
    assert r_sw.json()["id"] == ws2_id
    assert client.get("/api/v1/brands").json() == []
    assert client.post("/api/v1/brands", json={"brand_id": "client2-brand", "name": "Client Two"}).status_code == 201
    assert [b["name"] for b in client.get("/api/v1/brands").json()] == ["Client Two"]

    # Restricted member of ws_client_1 CANNOT switch to or access ws_client_2
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.post("/api/v1/auth/login", json={"username": "client1_only", "password": "Client1Pass_2026!@#"}).status_code == 200
    assert [b["name"] for b in client.get("/api/v1/brands").json()] == ["Client One"]
    assert client.post(f"/api/v1/workspaces/{ws2_id}/switch").status_code == 403
    assert client.get("/api/v1/brands", headers={"X-Workspace-Id": ws2_id}).status_code == 403


def test_shared_public_vs_private_cases_isolation(client, db_session, monkeypatch):
    """Platform-public cases (tenant_id=NULL) are read-only for tenants; private cases stay strictly isolated."""
    _enable_auth(monkeypatch)
    _provision_tenant(db_session, org_id="org_p1", ws_id="ws_p1", username="p1_admin", password="P1Pass_2026!@#")
    _provision_tenant(db_session, org_id="org_p2", ws_id="ws_p2", username="p2_admin", password="P2Pass_2026!@#")

    # Seed one platform-public case (tenant_id=None) and one org_p1 private case
    clear_session_tenant(db_session)
    pub_case = ReferenceCase(
        case_id="TH-PUB-001",
        code="TH-PUB-001",
        tenant_id=None,
        workspace_id=None,
        title_zh="平台公共精选案例",
        url="https://www.threads.net/@pub/post/1",
        author="@pub",
        post_date=date(2026, 1, 1),
        human_confirmation="已确认",
        status="ADMITTED",
        source={"first_post": "public post text"},
        assessment={},
        form="故事",
        valence="正向",
        usage_scope="主体",
        insertion="允许",
    )
    priv_case = ReferenceCase(
        case_id="TH-PRIV-001",
        code="TH-PRIV-001",
        tenant_id="org_p1",
        workspace_id="ws_p1",
        title_zh="租户 P1 私有案例",
        url="https://www.threads.net/@p1/post/1",
        author="@p1",
        post_date=date(2026, 1, 2),
        human_confirmation="已确认",
        status="ADMITTED",
        source={"first_post": "p1 private post text"},
        assessment={},
        form="故事",
        valence="正向",
        usage_scope="主体",
        insertion="允许",
    )
    db_session.add_all([pub_case, priv_case])
    db_session.commit()

    # Tenant P1 sees BOTH public and its own private case
    assert client.post("/api/v1/auth/login", json={"username": "p1_admin", "password": "P1Pass_2026!@#"}).status_code == 200
    p1_ids = {c["case_id"] for c in client.get("/api/v1/cases").json()}
    assert {"TH-PUB-001", "TH-PRIV-001"}.issubset(p1_ids)

    # Tenant P2 sees public case, CANNOT see P1's private case, CANNOT mutate public case
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.post("/api/v1/auth/login", json={"username": "p2_admin", "password": "P2Pass_2026!@#"}).status_code == 200
    p2_ids = {c["case_id"] for c in client.get("/api/v1/cases").json()}
    assert "TH-PUB-001" in p2_ids
    assert "TH-PRIV-001" not in p2_ids
    assert client.get("/api/v1/cases/TH-PRIV-001").status_code == 404
    assert client.patch("/api/v1/cases/TH-PUB-001", json={"title_zh": "Tampered"}).status_code == 403
    assert client.post("/api/v1/cases/TH-PUB-001/archive", json={"reason": "tamper"}).status_code == 403


def test_active_threads_user_id_partial_unique_allows_disconnect_and_reconnect(db_session):
    """Decision #7: threads_user_id blocks duplicate ACTIVE ownership across tenants but allows reconnect after DISCONNECTED."""
    clear_session_tenant(db_session)
    acc1 = Account(
        tenant_id="org_1",
        workspace_id="ws_1",
        handle="@creator",
        threads_user_id="th_user_777888",
        display_name="Creator 1",
        status="ACTIVE",
    )
    db_session.add(acc1)
    db_session.commit()

    # Another tenant cannot hijack the same active threads_user_id
    acc2_dup = Account(
        tenant_id="org_2",
        workspace_id="ws_2",
        handle="@creator",
        threads_user_id="th_user_777888",
        display_name="Creator Hijack",
        status="ACTIVE",
    )
    db_session.add(acc2_dup)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Once Tenant 1 disconnects, Tenant 2 can cleanly connect the same Threads account
    acc1.status = "DISCONNECTED"
    db_session.commit()

    acc2_ok = Account(
        tenant_id="org_2",
        workspace_id="ws_2",
        handle="@creator",
        threads_user_id="th_user_777888",
        display_name="Creator Migrated",
        status="ACTIVE",
    )
    db_session.add(acc2_ok)
    db_session.commit()
    assert acc2_ok.id is not None


def test_tenant_api_key_scoping_and_revocation(client, db_session, monkeypatch):
    """Tenant API keys authenticate strictly into their own workspace and fail immediately once revoked."""
    _enable_auth(monkeypatch)
    _provision_tenant(db_session, org_id="org_k1", ws_id="ws_k1", username="k1_admin", password="K1Pass_2026!@#")
    _provision_tenant(db_session, org_id="org_k2", ws_id="ws_k2", username="k2_admin", password="K2Pass_2026!@#")

    assert client.post("/api/v1/auth/login", json={"username": "k1_admin", "password": "K1Pass_2026!@#"}).status_code == 200
    assert client.post("/api/v1/brands", json={"brand_id": "k1-brand", "name": "K1 Brand"}).status_code == 201
    r_key = client.post("/api/v1/api-keys", json={"name": "K1 Automation", "role": "admin"})
    assert r_key.status_code == 201
    raw_key = r_key.json()["raw_key"]
    key_id = r_key.json()["id"]
    assert raw_key.startswith("thk_")

    # Logout cookie, authenticate via X-API-Key
    assert client.post("/api/v1/auth/logout").status_code == 200
    r_brands = client.get("/api/v1/brands", headers={"X-API-Key": raw_key})
    assert r_brands.status_code == 200
    assert [b["name"] for b in r_brands.json()] == ["K1 Brand"]

    # Cross-workspace header with tenant API key is rejected with 403
    assert client.get("/api/v1/brands", headers={"X-API-Key": raw_key, "X-Workspace-Id": "ws_k2"}).status_code == 403

    # Revoke key -> subsequent request rejected with 401
    assert client.delete(f"/api/v1/api-keys/{key_id}", headers={"X-API-Key": raw_key}).status_code == 200
    assert client.get("/api/v1/brands", headers={"X-API-Key": raw_key}).status_code == 401


def test_tenant_dry_run_mode_and_pg_rls_ddl_coverage(client, db_session, monkeypatch):
    """Tenant-level dry_run_mode blocks dry_run=false even when global flag is false; PG RLS DDL covers all tables."""
    _enable_auth(monkeypatch)
    monkeypatch.setattr(settings, "threads_publish_dry_run", False)
    _provision_tenant(db_session, org_id="org_dr", ws_id="ws_dr", username="dr_admin", password="DrPass_2026!@#")

    assert client.post("/api/v1/auth/login", json={"username": "dr_admin", "password": "DrPass_2026!@#"}).status_code == 200
    assert client.get("/api/v1/organization").json()["dry_run_mode"] is True

    # Even with global dry_run=False, tenant dry_run_mode=True blocks dry_run=False
    r_blocked = client.post("/api/v1/feedbacks/insights/collect", json={"dry_run": False})
    assert r_blocked.status_code == 403
    assert "租户级演练模式" in r_blocked.text

    # Admin disables tenant dry_run_mode -> now allowed
    assert client.patch("/api/v1/organization", json={"dry_run_mode": False}).status_code == 200
    assert client.post("/api/v1/feedbacks/insights/collect", json={"dry_run": False}).status_code == 200

    # Verify PostgreSQL RLS DDL enforces BOTH app.tenant_id AND app.workspace_id on all private & shared tables
    up_sql = "\n".join(generate_pg_rls_upgrade_sql())
    down_sql = "\n".join(generate_pg_rls_downgrade_sql())
    for tbl in TENANT_PRIVATE_TABLES:
        assert f'ALTER TABLE "{tbl}" FORCE ROW LEVEL SECURITY' in up_sql
        assert f'DROP POLICY IF EXISTS tenant_workspace_isolation ON "{tbl}"' in down_sql
    for tbl in TENANT_SHARED_OR_PRIVATE_TABLES:
        assert f'ALTER TABLE "{tbl}" FORCE ROW LEVEL SECURITY' in up_sql
    assert "current_setting('app.tenant_id', true)" in up_sql
    assert "current_setting('app.workspace_id', true)" in up_sql
