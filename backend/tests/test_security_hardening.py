"""Security regression tests covering SEC-01 through SEC-10."""

from __future__ import annotations

import base64
import io
import zipfile
from pathlib import Path

import pytest

from app.core.config import DEFAULT_DEV_ENCRYPTION_KEY, Settings, validate_production_security
from app.core.security import reset_rate_limits
from app.services.admission import _validate_safe_external_url
from app.services.asset_renderer import AssetRenderer
from app.services.case_importer import sanitize_csv_cell


def test_sec01_session_auth_login_cookie_and_logout(client, monkeypatch):
    from app.core.config import settings

    reset_rate_limits()
    monkeypatch.setattr(settings, "api_auth_enabled", True)
    monkeypatch.setattr(settings, "api_admin_username", "secadmin")
    monkeypatch.setattr(settings, "api_admin_password", "StrongPass_2026!@#")
    monkeypatch.setattr(settings, "api_session_secret", "unit-test-session-secret-key-32chars!")

    # Public endpoints stay accessible
    assert client.get("/health").status_code == 200
    assert client.get("/api/v1/system/runtime-mode").status_code == 200
    me_unauth = client.get("/api/v1/auth/me").json()
    assert me_unauth["auth_enabled"] is True
    assert me_unauth["authenticated"] is False

    # Protected API rejects unauthenticated access
    r_denied = client.get("/api/v1/brands")
    assert r_denied.status_code == 401

    # Wrong password rejected
    r_bad = client.post("/api/v1/auth/login", json={"username": "secadmin", "password": "wrong"})
    assert r_bad.status_code == 401

    # Valid login sets HttpOnly cookie and grants access
    r_ok = client.post("/api/v1/auth/login", json={"username": "secadmin", "password": "StrongPass_2026!@#"})
    assert r_ok.status_code == 200
    set_cookie = r_ok.headers.get("set-cookie", "").lower()
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie

    assert client.get("/api/v1/brands").status_code == 200
    assert client.get("/api/v1/auth/me").json()["authenticated"] is True

    # Logout revokes session cookie
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.get("/api/v1/brands").status_code == 401


def test_sec02_asset_renderer_disables_html_fallback_and_produces_signed_png(client, tmp_path):
    renderer = AssetRenderer(output_dir=tmp_path, use_playwright=False)
    url = renderer.render(
        "profile-card",
        {
            "first_name": "Alex</script><script>alert(1)</script>",
            "age": 27,
            "theme": {"accent_color": "red; background:url(javascript:alert(1))"},
            "interest_tags": ["coffee"],
            "prompts": [{"question": "Q", "answer": "<!-- comment -->"}],
        },
    )
    # Phase 3 (S-04): HTML fallback is permanently disabled — always outputs a signed PNG URL
    assert url.startswith("/api/v1/assets/signed/")
    assert not url.endswith(".html")
    png_files = list(tmp_path.rglob("*.png"))
    assert len(png_files) >= 1
    assert png_files[0].read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert list(tmp_path.rglob("*.html")) == []


def test_sec03_production_startup_guard_rejects_default_or_short_key():
    # Development allows default key
    dev_cfg = Settings(environment="development", app_encryption_key=DEFAULT_DEV_ENCRYPTION_KEY)
    validate_production_security(dev_cfg)

    # Production rejects default key
    prod_default = Settings(environment="production", app_encryption_key=DEFAULT_DEV_ENCRYPTION_KEY)
    with pytest.raises(RuntimeError, match="APP_ENCRYPTION_KEY"):
        validate_production_security(prod_default)

    # Production rejects short key
    prod_short = Settings(environment="production", app_encryption_key="short-key")
    with pytest.raises(RuntimeError, match="APP_ENCRYPTION_KEY"):
        validate_production_security(prod_short)

    # Production accepts >= 32-char custom key
    prod_ok = Settings(environment="production", app_encryption_key="A" * 40, api_auth_enabled=False)
    validate_production_security(prod_ok)


def test_sec04_ssrf_blocks_private_ips_and_non_threads_hosts():
    for bad_url in [
        "http://169.254.169.254/latest/meta-data/",
        "http://127.0.0.1:8001/health",
        "http://localhost:6379/",
        "https://evil.example.com/post/123",
        "file:///etc/passwd",
    ]:
        ok, _reason = _validate_safe_external_url(bad_url)
        assert ok is False, f"Expected SSRF guard to block {bad_url}"


def test_sec05_batch_import_blocks_zip_bomb_path_traversal_and_csv_formula(client):
    reset_rate_limits()

    # 1. Zip path traversal member blocked
    buf_trav = io.BytesIO()
    with zipfile.ZipFile(buf_trav, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("../../evil.txt", "boom")
    r_trav = client.post(
        "/api/v1/cases/import",
        json={
            "filename": "evil.xlsx",
            "content_base64": base64.b64encode(buf_trav.getvalue()).decode("ascii"),
        },
    )
    assert r_trav.status_code == 422
    assert "非法路径" in r_trav.text

    # 2. Zip bomb (single member > 5MB uncompressed) blocked
    buf_bomb = io.BytesIO()
    with zipfile.ZipFile(buf_bomb, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/workbook.xml", "A" * (6 * 1024 * 1024))
    r_bomb = client.post(
        "/api/v1/cases/import",
        json={
            "filename": "bomb.xlsx",
            "content_base64": base64.b64encode(buf_bomb.getvalue()).decode("ascii"),
        },
    )
    assert r_bomb.status_code == 422
    assert "安全上限" in r_bomb.text

    # 3. CSV formula neutralization helper
    assert sanitize_csv_cell("=CMD|' /C calc'!A0").startswith("'")
    assert sanitize_csv_cell("normal text") == "normal text"


def test_sec07_rate_limit_enforced_on_login_endpoint(client, monkeypatch):
    from app.core.config import settings

    reset_rate_limits()
    monkeypatch.setattr(settings, "api_auth_enabled", True)
    monkeypatch.setattr(settings, "api_admin_password", "StrongPass_2026!@#")
    monkeypatch.setattr(settings, "rate_limit_enabled", True)

    statuses = []
    for _ in range(11):
        r = client.post("/api/v1/auth/login", json={"username": "admin", "password": "bad"})
        statuses.append(r.status_code)
    assert 429 in statuses


def test_sec09_and_sec10_security_headers_and_limit_bounds(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") == "DENY"
    assert r.headers.get("referrer-policy") == "strict-origin-when-cross-origin"

    # Unbounded limit > 200 rejected on /api/v1/test-api/logs
    r_lim = client.get("/api/v1/test-api/logs?limit=99999")
    assert r_lim.status_code == 422


def test_sec01_multi_user_rbac_and_password_lifecycle(client, monkeypatch):
    from app.core.config import settings

    reset_rate_limits()
    monkeypatch.setattr(settings, "api_auth_enabled", True)
    monkeypatch.setattr(settings, "api_admin_username", "root_admin")
    monkeypatch.setattr(settings, "api_admin_password", "RootAdmin_2026!@#")
    monkeypatch.setattr(settings, "api_session_secret", "rbac-test-session-secret-32chars!!")

    # 1. Bootstrap admin login auto-creates admin in users table
    r_login = client.post("/api/v1/auth/login", json={"username": "root_admin", "password": "RootAdmin_2026!@#"})
    assert r_login.status_code == 200, r_login.text
    assert r_login.json()["role"] == "admin"

    # Admin lists users (must not leak password_hash)
    r_users = client.get("/api/v1/users")
    assert r_users.status_code == 200
    assert len(r_users.json()) == 1
    admin_id = r_users.json()[0]["id"]
    assert "password_hash" not in r_users.json()[0]

    # Last active admin cannot be demoted or deactivated
    r_demote_last = client.patch(f"/api/v1/users/{admin_id}", json={"role": "operator"})
    assert r_demote_last.status_code == 409

    # 2. Admin creates an operator and a reviewer
    r_op = client.post(
        "/api/v1/users",
        json={"username": "ops_bob", "display_name": "Bob Ops", "role": "operator", "password": "OpsPassword_123!"},
    )
    assert r_op.status_code == 201, r_op.text
    op_id = r_op.json()["id"]

    r_rev = client.post(
        "/api/v1/users",
        json={"username": "rev_alice", "display_name": "Alice Rev", "role": "reviewer", "password": "RevPassword_123!"},
    )
    assert r_rev.status_code == 201, r_rev.text

    # 3. Login as operator -> verify RBAC restrictions
    assert client.post("/api/v1/auth/logout").status_code == 200
    r_op_login = client.post("/api/v1/auth/login", json={"username": "ops_bob", "password": "OpsPassword_123!"})
    assert r_op_login.status_code == 200
    assert r_op_login.json()["role"] == "operator"

    # Operator (unified 内容运营) can read brands & approve candidates (404 on missing), CANNOT list users (403) or edit Meta config (403)
    assert client.get("/api/v1/brands").status_code == 200
    assert client.get("/api/v1/users").status_code == 403
    assert client.post("/api/v1/candidates/nonexistent/approve", json={}).status_code == 404
    assert (
        client.put(
            "/api/v1/test-api/config",
            json={"app_name": "X", "threads_app_id": "1", "redirect_uri": "https://example.com/cb"},
        ).status_code
        == 403
    )

    # Operator changes own password -> old password fails, new password works
    r_chpwd = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "OpsPassword_123!", "new_password": "NewOpsPassword_456!"},
    )
    assert r_chpwd.status_code == 200
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.post("/api/v1/auth/login", json={"username": "ops_bob", "password": "OpsPassword_123!"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"username": "ops_bob", "password": "NewOpsPassword_456!"}).status_code == 200

    # 4. Login as reviewer -> passes reviewer RBAC (404 on missing candidate, NOT 403), still blocked from /users (403)
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.post("/api/v1/auth/login", json={"username": "rev_alice", "password": "RevPassword_123!"}).status_code == 200
    assert client.get("/api/v1/users").status_code == 403
    assert client.post("/api/v1/candidates/nonexistent/approve", json={}).status_code == 404

    # 5. Admin deactivates operator -> operator login rejected with 403
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.post("/api/v1/auth/login", json={"username": "root_admin", "password": "RootAdmin_2026!@#"}).status_code == 200
    assert client.patch(f"/api/v1/users/{op_id}", json={"is_active": False}).status_code == 200
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.post("/api/v1/auth/login", json={"username": "ops_bob", "password": "NewOpsPassword_456!"}).status_code == 403


def test_sec11_publish_and_account_maintenance_rbac_guards(client, monkeypatch):
    """Vulnerability #1: operator cannot invoke publish write/execute, ignore comment, or admin token endpoints."""
    from app.core.config import settings

    reset_rate_limits()
    monkeypatch.setattr(settings, "api_auth_enabled", True)
    monkeypatch.setattr(settings, "api_admin_username", "sec_admin")
    monkeypatch.setattr(settings, "api_admin_password", "SecAdmin_2026!@#")
    monkeypatch.setattr(settings, "api_session_secret", "sec11-test-session-secret-32chars!")

    assert client.post("/api/v1/auth/login", json={"username": "sec_admin", "password": "SecAdmin_2026!@#"}).status_code == 200
    assert (
        client.post(
            "/api/v1/users",
            json={"username": "op_user", "display_name": "Op", "role": "operator", "password": "OpPass_2026!@#"},
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/users",
            json={"username": "rev_user", "display_name": "Rev", "role": "reviewer", "password": "RevPass_2026!@#"},
        ).status_code
        == 201
    )

    # Login as operator (unified 内容运营) -> passes publish & comment ignore RBAC (404, not 403),
    # STILL strictly blocked (403) from admin-only account credential/token verification & refresh endpoints!
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.post("/api/v1/auth/login", json={"username": "op_user", "password": "OpPass_2026!@#"}).status_code == 200

    assert client.post("/api/v1/publish/tasks", json={"candidate_id": "missing"}).status_code == 404
    assert client.patch("/api/v1/publish/tasks/missing", json={}).status_code == 404
    assert client.delete("/api/v1/publish/tasks/missing").status_code == 404
    assert client.post("/api/v1/publish/tasks/missing/execute").status_code == 404
    assert client.post("/api/v1/engage/comments/missing/ignore").status_code == 404
    # Case library review / edit / archive / import are strictly Admin-only (403 for operator)
    assert client.get("/api/v1/cases").status_code == 200
    assert client.post("/api/v1/cases/missing/archive", json={"reason": "test archive"}).status_code == 403
    assert client.post("/api/v1/cases/missing/restore").status_code == 403
    assert client.patch("/api/v1/cases/missing", json={"title_zh": "hack"}).status_code == 403
    assert client.post("/api/v1/cases/import", json={"filename": "a.csv", "content_base64": "AAAA"}).status_code == 403
    assert client.get("/api/v1/publish/accounts/verify").status_code == 403
    assert client.post("/api/v1/accounts/missing/verify").status_code == 403
    assert client.post("/api/v1/accounts/missing/refresh-token").status_code == 403

    # Login as reviewer -> passes publish & comment ignore RBAC (404, not 403), still blocked from admin token ops (403)
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.post("/api/v1/auth/login", json={"username": "rev_user", "password": "RevPass_2026!@#"}).status_code == 200

    assert client.post("/api/v1/publish/tasks", json={"candidate_id": "missing"}).status_code == 404
    assert client.patch("/api/v1/publish/tasks/missing", json={}).status_code == 404
    assert client.delete("/api/v1/publish/tasks/missing").status_code == 404
    assert client.post("/api/v1/publish/tasks/missing/execute").status_code == 404
    assert client.post("/api/v1/engage/comments/missing/ignore").status_code == 404
    # Case library review / edit / archive / import are strictly Admin-only (403 for operator)
    assert client.get("/api/v1/cases").status_code == 200
    assert client.post("/api/v1/cases/missing/archive", json={"reason": "test archive"}).status_code == 403
    assert client.post("/api/v1/cases/missing/restore").status_code == 403
    assert client.patch("/api/v1/cases/missing", json={"title_zh": "hack"}).status_code == 403
    assert client.post("/api/v1/cases/import", json={"filename": "a.csv", "content_base64": "AAAA"}).status_code == 403
    assert client.get("/api/v1/publish/accounts/verify").status_code == 403
    assert client.post("/api/v1/accounts/missing/verify").status_code == 403
    assert client.post("/api/v1/accounts/missing/refresh-token").status_code == 403


def test_sec12_global_dry_run_cannot_be_bypassed_by_client(client, monkeypatch):
    """Vulnerability #2: when THREADS_PUBLISH_DRY_RUN=true, client dry_run=false is rejected with 403."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "threads_publish_dry_run", True)

    endpoints_expecting_403 = [
        ("POST", "/api/v1/feedbacks/insights/collect", {"dry_run": False}),
        ("POST", "/api/v1/analytics/followers/record", {"account_id": "acc-1", "dry_run": False}),
        ("POST", "/api/v1/memory/import/acc-1?dry_run=false", None),
        ("POST", "/api/v1/engage/posts/task-1/comments/sync?dry_run=false", None),
        ("POST", "/api/v1/engage/comments/cmt-1/approve-reply", {"reply_text": "hello", "approved_by": "op", "dry_run": False}),
        ("POST", "/api/v1/engage/posts/task-1/delete", {"reason": "test reason", "confirm": True, "dry_run": False}),
    ]
    for method, url, payload in endpoints_expecting_403:
        resp = client.request(method, url, json=payload) if payload is not None else client.request(method, url)
        assert resp.status_code == 403, f"Expected 403 for {method} {url}, got {resp.status_code}: {resp.text}"
        assert "THREADS_PUBLISH_DRY_RUN" in resp.text

    # Default / dry_run=true remains allowed (e.g. batch insights collect returns 200 in dry-run)
    r_ok = client.post("/api/v1/feedbacks/insights/collect", json={"dry_run": True})
    assert r_ok.status_code == 200


def test_sec13_audit_actor_identity_cannot_be_spoofed_when_auth_enabled(client, db_session, monkeypatch):
    """Vulnerability #3: authenticated sessions ALWAYS record AuthUser.username, ignoring spoofed operator/approved_by."""
    from datetime import datetime, timezone
    from sqlalchemy import select

    from app.core.config import settings
    from app.models.account import Account
    from app.models.brand import Brand, BrandVersion
    from app.models.case import CaseAdmissionAudit, ReferenceCase
    from app.models.memory_engage import PostComment
    from app.models.publish import PublishTask
    from app.services.seed_loader import load_brand_from_json, load_persona_from_json, load_seed_cases

    reset_rate_limits()
    load_brand_from_json(db_session)
    load_persona_from_json(db_session)
    load_seed_cases(db_session)

    monkeypatch.setattr(settings, "api_auth_enabled", True)
    monkeypatch.setattr(settings, "api_admin_username", "real_admin")
    monkeypatch.setattr(settings, "api_admin_password", "RealAdmin_2026!@#")
    monkeypatch.setattr(settings, "api_session_secret", "sec13-test-session-secret-32chars!")
    monkeypatch.setattr(settings, "threads_publish_dry_run", True)

    assert client.post("/api/v1/auth/login", json={"username": "real_admin", "password": "RealAdmin_2026!@#"}).status_code == 200

    # 1. Brand update & rollback ignore spoofed operator
    seeded_brand = db_session.scalar(select(Brand))
    assert seeded_brand is not None
    bid = seeded_brand.brand_id

    r_brand = client.patch(
        f"/api/v1/brands/{bid}",
        json={"change_note": "spoof test", "operator": "fake_ceo"},
    )
    assert r_brand.status_code == 200, r_brand.text
    latest_bv = db_session.scalar(
        select(BrandVersion).where(BrandVersion.brand_id == bid).order_by(BrandVersion.version.desc())
    )
    assert latest_bv is not None
    assert latest_bv.operator == "real_admin"

    r_rb = client.post(f"/api/v1/brands/{bid}/rollback/{latest_bv.version}")
    assert r_rb.status_code == 200, r_rb.text
    rb_bv = db_session.scalar(
        select(BrandVersion).where(BrandVersion.brand_id == bid).order_by(BrandVersion.version.desc())
    )
    assert rb_bv is not None
    assert rb_bv.operator == "real_admin"

    # 2. Case update, archive, restore ignore spoofed operator
    first_case = db_session.scalar(select(ReferenceCase).order_by(ReferenceCase.case_id.asc()))
    assert first_case is not None
    cid = first_case.case_id

    r_upd = client.patch(f"/api/v1/cases/{cid}", json={"title_zh": first_case.title_zh, "operator": "fake_editor"})
    assert r_upd.status_code == 200, r_upd.text
    r_arc = client.post(f"/api/v1/cases/{cid}/archive", json={"reason": "test archive", "operator": "fake_archiver"})
    assert r_arc.status_code == 200, r_arc.text
    r_res = client.post(f"/api/v1/cases/{cid}/restore?operator=fake_restorer")
    assert r_res.status_code == 200, r_res.text

    audits = list(
        db_session.scalars(
            select(CaseAdmissionAudit)
            .where(CaseAdmissionAudit.case_id == cid, CaseAdmissionAudit.action.in_(["UPDATE", "ARCHIVE", "RESTORE"]))
        ).all()
    )
    assert len(audits) >= 3
    for a in audits:
        assert a.operator == "real_admin", f"Expected real_admin for {a.action}, got {a.operator}"

    # 3. Engage approve-reply ignores spoofed approved_by
    acct = db_session.scalar(select(Account))
    assert acct is not None
    task = PublishTask(
        account_id=acct.id,
        scheduled_at=datetime.now(timezone.utc),
        status="PUBLISHED",
        threads_post_id="dry_post_sec13",
    )
    db_session.add(task)
    db_session.flush()
    cmt = PostComment(
        publish_task_id=task.id,
        account_id=acct.id,
        threads_post_id="dry_post_sec13",
        threads_comment_id="dry_cmt_sec13",
        author_username="@reader",
        comment_text="Love this!",
        reply_draft="Thank you so much!",
        status="DRAFT_READY",
    )
    db_session.add(cmt)
    db_session.commit()

    r_rep = client.post(
        f"/api/v1/engage/comments/{cmt.id}/approve-reply",
        json={"reply_text": "Thank you so much!", "approved_by": "fake_reviewer", "dry_run": True},
    )
    assert r_rep.status_code == 200, r_rep.text
    assert r_rep.json()["approved_by"] == "real_admin"
    db_session.refresh(cmt)
    assert cmt.approved_by == "real_admin"
