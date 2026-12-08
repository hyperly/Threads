"""Phase 2 Governance & Security Regression Tests:
- 4-role resource:action RBAC + /auth/me/permissions + scoped API keys
- Owner separation of duties & last-owner guard
- Four-Eyes principle (blocking self-approval on PR/all posts)
- Revocable DB-backed sessions (preventing cookie replay after logout / logout-all)
- Double-submit CSRF protection
- Single-use 72h workspace invitations
- Append-only audit_logs secret redaction, immutability, pagination & SIEM CSV export
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.security import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME, hash_password, reset_rate_limits
from app.core.tenancy import tenant_context
from app.models.audit import AuditLog
from app.models.candidate import Candidate
from app.models.tenancy import Membership, Organization, Workspace
from app.models.user import User


def _setup_org_and_users(db, *, org_id="org_p2", ws_id="ws_p2"):
    org = Organization(id=org_id, name="Phase2 Org", slug=org_id, status="ACTIVE", dry_run_mode=True)
    ws = Workspace(id=ws_id, tenant_id=org_id, name="Phase2 WS", slug=ws_id, status="ACTIVE")
    owner = User(
        username="p2_owner",
        display_name="Owner",
        role="admin",
        password_hash=hash_password("OwnerPass_2026!@#"),
        is_active=True,
    )
    admin = User(
        username="p2_admin",
        display_name="Admin",
        role="admin",
        password_hash=hash_password("AdminPass_2026!@#"),
        is_active=True,
    )
    rev1 = User(
        username="p2_rev1",
        display_name="Rev1",
        role="reviewer",
        password_hash=hash_password("Rev1Pass_2026!@#"),
        is_active=True,
    )
    rev2 = User(
        username="p2_rev2",
        display_name="Rev2",
        role="reviewer",
        password_hash=hash_password("Rev2Pass_2026!@#"),
        is_active=True,
    )
    editor = User(
        username="p2_editor",
        display_name="Editor",
        role="operator",
        password_hash=hash_password("EditorPass_2026!@#"),
        is_active=True,
    )
    db.add_all([org, ws, owner, admin, rev1, rev2, editor])
    db.flush()
    db.add_all(
        [
            Membership(tenant_id=org_id, workspace_id=ws_id, user_id=owner.id, role="owner", status="ACTIVE"),
            Membership(tenant_id=org_id, workspace_id=ws_id, user_id=admin.id, role="admin", status="ACTIVE"),
            Membership(tenant_id=org_id, workspace_id=ws_id, user_id=rev1.id, role="reviewer", status="ACTIVE"),
            Membership(tenant_id=org_id, workspace_id=ws_id, user_id=rev2.id, role="reviewer", status="ACTIVE"),
            Membership(tenant_id=org_id, workspace_id=ws_id, user_id=editor.id, role="editor", status="ACTIVE"),
        ]
    )
    db.commit()
    return org, ws, owner, admin, rev1, rev2, editor


def _enable_auth(monkeypatch, *, csrf: bool = False) -> None:
    reset_rate_limits()
    monkeypatch.setattr(settings, "api_auth_enabled", True)
    monkeypatch.setattr(settings, "api_admin_username", "boot_admin")
    monkeypatch.setattr(settings, "api_admin_password", "BootPass_2026!@#")
    monkeypatch.setattr(settings, "api_session_secret", "phase2-governance-test-secret-32c!")
    monkeypatch.setattr(settings, "csrf_protection_enabled", csrf)


def test_resource_action_permissions_and_scoped_api_keys(client, db_session, monkeypatch):
    _enable_auth(monkeypatch)
    _setup_org_and_users(db_session)

    # Owner gets org:delete + review:approve + audit:read
    assert client.post("/api/v1/auth/login", json={"username": "p2_owner", "password": "OwnerPass_2026!@#"}).status_code == 200
    owner_perms = set(client.get("/api/v1/auth/me/permissions").json()["permissions"])
    assert "org:delete" in owner_perms
    assert "review:approve" in owner_perms
    assert "audit:read" in owner_perms

    # Create a scoped API key with role=reviewer but ONLY scopes=["candidate:read"]
    r_key = client.post(
        "/api/v1/api-keys",
        json={"name": "Readonly Bot", "role": "reviewer", "scopes": ["candidate:read"]},
    )
    assert r_key.status_code == 201
    scoped_key = r_key.json()["raw_key"]

    # Admin does NOT have org:delete
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.post("/api/v1/auth/login", json={"username": "p2_admin", "password": "AdminPass_2026!@#"}).status_code == 200
    admin_perms = set(client.get("/api/v1/auth/me/permissions").json()["permissions"])
    assert "org:delete" not in admin_perms
    assert "audit:read" in admin_perms

    # Unified operator (内容运营) has creation + review + publish, but lacks admin-only audit:read / org:update / billing:manage
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.post("/api/v1/auth/login", json={"username": "p2_editor", "password": "EditorPass_2026!@#"}).status_code == 200
    editor_perms = set(client.get("/api/v1/auth/me/permissions").json()["permissions"])
    assert "generation:create" in editor_perms
    assert "review:approve" in editor_perms
    assert "publish:execute_now" in editor_perms
    assert "audit:read" not in editor_perms
    assert "org:update" not in editor_perms
    assert "billing:manage" not in editor_perms

    # Scoped API key with only candidate:read is blocked from review:approve (403)
    assert client.post("/api/v1/auth/logout").status_code == 200
    r_denied = client.post(
        "/api/v1/candidates/missing/approve",
        json={},
        headers={"X-API-Key": scoped_key},
    )
    assert r_denied.status_code == 403
    assert "review:approve" in r_denied.text


def test_owner_protection_and_separation_of_duties(client, db_session, monkeypatch):
    _enable_auth(monkeypatch)
    _org, _ws, owner, admin, rev1, _rev2, _editor = _setup_org_and_users(db_session)

    # Admin CANNOT edit or delete Owner, CANNOT promote anyone to Owner, CANNOT invite as Owner
    assert client.post("/api/v1/auth/login", json={"username": "p2_admin", "password": "AdminPass_2026!@#"}).status_code == 200
    assert client.patch(f"/api/v1/users/{owner.id}", json={"display_name": "Hacked Owner"}).status_code == 403
    assert client.delete(f"/api/v1/users/{owner.id}").status_code == 403
    assert client.patch(f"/api/v1/users/{rev1.id}", json={"role": "owner"}).status_code == 403
    assert (
        client.post(
            "/api/v1/users",
            json={"username": "fake_owner", "display_name": "Fake", "role": "owner", "password": "FakePass_2026!@#"},
        ).status_code
        == 403
    )
    assert (
        client.post("/api/v1/workspaces/invitations", json={"email": "boss@acme.io", "role": "owner"}).status_code
        == 403
    )

    # Owner CANNOT demote the last active owner (409)
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.post("/api/v1/auth/login", json={"username": "p2_owner", "password": "OwnerPass_2026!@#"}).status_code == 200
    assert client.patch(f"/api/v1/users/{owner.id}", json={"role": "admin"}).status_code == 409


def test_four_eyes_principle_blocks_self_approval_when_enabled(client, db_session, monkeypatch):
    _enable_auth(monkeypatch)
    org, ws, _owner, _admin, rev1, _rev2, _editor = _setup_org_and_users(db_session)

    # Enable require_four_eyes_pr on org
    assert client.post("/api/v1/auth/login", json={"username": "p2_owner", "password": "OwnerPass_2026!@#"}).status_code == 200
    r_org = client.patch("/api/v1/organization", json={"require_four_eyes_pr": True})
    assert r_org.status_code == 200
    assert r_org.json()["require_four_eyes_pr"] is True

    # Seed a PR candidate authored by rev1
    with tenant_context(db_session, tenant_id=org.id, workspace_id=ws.id):
        cand = Candidate(
            created_by_user_id=rev1.id,
            genre="short-story",
            post_type="PR贴",
            body="Natural PR post authored by rev1",
            review_status="PENDING_REVIEW",
        )
        db_session.add(cand)
        db_session.commit()
        cand_id = cand.id

    # rev1 (author) CANNOT approve own PR post -> 403 Four-Eyes blocked
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.post("/api/v1/auth/login", json={"username": "p2_rev1", "password": "Rev1Pass_2026!@#"}).status_code == 200
    r_self = client.post(f"/api/v1/candidates/{cand_id}/approve", json={})
    assert r_self.status_code == 403
    assert "四眼原则" in r_self.text

    # rev2 (independent reviewer) CAN approve rev1's PR post -> 200 OK
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.post("/api/v1/auth/login", json={"username": "p2_rev2", "password": "Rev2Pass_2026!@#"}).status_code == 200
    r_ok = client.post(f"/api/v1/candidates/{cand_id}/approve", json={})
    assert r_ok.status_code == 200, r_ok.text
    assert r_ok.json()["candidate"]["review_status"] == "APPROVED"


def test_revocable_sessions_prevent_cookie_replay_after_logout_and_logout_all(client, db_session, monkeypatch):
    _enable_auth(monkeypatch)
    _setup_org_and_users(db_session)

    # Login and capture raw session cookie value
    r_in = client.post("/api/v1/auth/login", json={"username": "p2_owner", "password": "OwnerPass_2026!@#"})
    assert r_in.status_code == 200
    stolen_cookie = client.cookies.get(SESSION_COOKIE_NAME)
    assert stolen_cookie

    assert client.get("/api/v1/brands").status_code == 200

    # Logout revokes session in DB -> replaying stolen_cookie MUST fail with 401!
    assert client.post("/api/v1/auth/logout").status_code == 200
    client.cookies.set(SESSION_COOKIE_NAME, stolen_cookie)
    assert client.get("/api/v1/brands").status_code == 401
    client.cookies.clear()

    # Create two sessions, then call /logout-all -> both revoked immediately
    assert client.post("/api/v1/auth/login", json={"username": "p2_owner", "password": "OwnerPass_2026!@#"}).status_code == 200
    sess1 = client.cookies.get(SESSION_COOKIE_NAME)
    client.cookies.clear()
    assert client.post("/api/v1/auth/login", json={"username": "p2_owner", "password": "OwnerPass_2026!@#"}).status_code == 200
    sess2 = client.cookies.get(SESSION_COOKIE_NAME)

    r_la = client.post("/api/v1/auth/logout-all")
    assert r_la.status_code == 200
    assert r_la.json()["revoked_count"] >= 2

    for tok in (sess1, sess2):
        client.cookies.set(SESSION_COOKIE_NAME, tok)
        assert client.get("/api/v1/brands").status_code == 401
        client.cookies.clear()


def test_double_submit_csrf_enforcement_for_cookie_writes(client, db_session, monkeypatch):
    _enable_auth(monkeypatch, csrf=True)
    _setup_org_and_users(db_session)

    assert client.post("/api/v1/auth/login", json={"username": "p2_owner", "password": "OwnerPass_2026!@#"}).status_code == 200
    csrf_val = client.cookies.get(CSRF_COOKIE_NAME)
    assert csrf_val

    # GET remains allowed without CSRF header
    assert client.get("/api/v1/organization").status_code == 200

    # Unsafe PATCH without X-CSRF-Token -> 403
    assert client.patch("/api/v1/organization", json={"name": "No CSRF"}).status_code == 403
    # Wrong X-CSRF-Token -> 403
    assert client.patch("/api/v1/organization", json={"name": "Bad CSRF"}, headers={"X-CSRF-Token": "wrong"}).status_code == 403
    # Matching X-CSRF-Token -> 200 OK
    r_ok = client.patch("/api/v1/organization", json={"name": "CSRF OK"}, headers={"X-CSRF-Token": csrf_val})
    assert r_ok.status_code == 200
    assert r_ok.json()["name"] == "CSRF OK"


def test_single_use_invitation_lifecycle(client, db_session, monkeypatch):
    _enable_auth(monkeypatch)
    _setup_org_and_users(db_session)

    assert client.post("/api/v1/auth/login", json={"username": "p2_owner", "password": "OwnerPass_2026!@#"}).status_code == 200
    r_inv = client.post("/api/v1/workspaces/invitations", json={"email": "invitee@acme.io", "role": "reviewer"})
    assert r_inv.status_code == 201, r_inv.text
    inv_token = r_inv.json()["invite_token"]
    assert inv_token.startswith("inv_")

    # Logout and accept invitation as new user
    assert client.post("/api/v1/auth/logout").status_code == 200
    r_acc = client.post(
        "/api/v1/auth/invitations/accept",
        json={
            "token": inv_token,
            "username": "invited_rev",
            "display_name": "Invited Reviewer",
            "password": "InvitedPass_2026!@#",
        },
    )
    assert r_acc.status_code == 201, r_acc.text
    assert r_acc.json()["role"] == "reviewer"
    assert "review:approve" in client.get("/api/v1/auth/me/permissions").json()["permissions"]

    # Replaying the same invite token MUST fail with 409 Conflict
    r_replay = client.post(
        "/api/v1/auth/invitations/accept",
        json={
            "token": inv_token,
            "username": "invited_rev2",
            "display_name": "Replay",
            "password": "InvitedPass_2026!@#",
        },
    )
    assert r_replay.status_code == 409


def test_append_only_audit_logs_redaction_immutability_and_siem_export(client, db_session, monkeypatch):
    _enable_auth(monkeypatch)
    org, ws, _owner, _admin, _rev1, _rev2, _editor = _setup_org_and_users(db_session)

    assert client.post("/api/v1/auth/login", json={"username": "p2_owner", "password": "OwnerPass_2026!@#"}).status_code == 200
    r_key = client.post("/api/v1/api-keys", json={"name": "Secret Key", "role": "editor"})
    assert r_key.status_code == 201
    raw_secret = r_key.json()["raw_key"]

    # Structured audit events endpoint records api_key.create with raw_key REDACTED
    r_ev = client.get("/api/v1/audit/events?action=api_key.create")
    assert r_ev.status_code == 200, r_ev.text
    assert int(r_ev.headers.get("X-Total-Count", "0")) >= 1
    ev = r_ev.json()[0]
    assert ev["actor_username"] == "p2_owner"
    assert ev["after_data"]["raw_key"] == "***CHANGED***"
    assert raw_secret not in r_ev.text

    # SIEM CSV export succeeds and never contains raw secret
    r_csv = client.get("/api/v1/audit/events/export")
    assert r_csv.status_code == 200
    assert "actor_username" in r_csv.text
    assert "api_key.create" in r_csv.text
    assert raw_secret not in r_csv.text

    # Immutability guard: updating or deleting an AuditLog row in ORM raises PermissionError
    with tenant_context(db_session, tenant_id=org.id, workspace_id=ws.id):
        log_row = db_session.scalar(select(AuditLog).where(AuditLog.action == "api_key.create"))
        assert log_row is not None
        log_row.summary = "Tampered summary"
        with pytest.raises(PermissionError, match="append-only"):
            db_session.commit()
        db_session.rollback()

        db_session.delete(log_row)
        with pytest.raises(PermissionError, match="append-only"):
            db_session.commit()
        db_session.rollback()
