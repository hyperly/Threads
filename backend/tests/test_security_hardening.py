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


def test_sec02_asset_renderer_escapes_script_breakout_and_sets_csp(client, tmp_path):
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
    assert url.startswith("/assets/") and url.endswith(".html")
    rendered_html = (tmp_path / Path(url).name).read_text(encoding="utf-8")
    # Unescaped </script> breakout must not exist in injected payload
    assert "Alex</script>" not in rendered_html
    assert "Alex<\\/script>" in rendered_html
    assert "<\\!--" in rendered_html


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

    # Operator can read brands, CANNOT list users (403), CANNOT approve candidates (403), CANNOT edit Meta config (403)
    assert client.get("/api/v1/brands").status_code == 200
    assert client.get("/api/v1/users").status_code == 403
    assert client.post("/api/v1/candidates/nonexistent/approve", json={}).status_code == 403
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
