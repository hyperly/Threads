from urllib.parse import parse_qs, urlparse

from sqlalchemy import select

from app.core.config import settings
from app.models.account import Account
from app.models.market import ApiSelfTestLog, MetaAppConfig
from app.services import threads_oauth
from app.services.threads_publisher import sanitize_error_message


def _seed_meta_config(db_session, *, redirect_uri: str = "https://demo.example.com/api/v1/oauth/threads/callback"):
    cfg = db_session.get(MetaAppConfig, "default")
    if cfg is None:
        cfg = MetaAppConfig(id="default")
        db_session.add(cfg)
    cfg.app_name = "Threads Demo App"
    cfg.threads_app_id = "1234567890"
    cfg.threads_app_secret = "super_secret_meta_key_999"
    cfg.redirect_uri = redirect_uri
    cfg.required_scopes = ["threads_basic", "threads_content_publish"]
    db_session.commit()


def test_oauth_preflight_detects_missing_and_non_https_redirect(client, db_session):
    threads_oauth.reset_oauth_states()

    r0 = client.get("/api/v1/oauth/threads/status")
    assert r0.status_code == 200, r0.text
    d0 = r0.json()
    assert d0["ready_for_live_oauth"] is False
    assert any("App ID" in m for m in d0["missing_items"])

    # HTTP redirect_uri should still be flagged as non-HTTPS
    _seed_meta_config(db_session, redirect_uri="http://localhost:8001/api/v1/oauth/threads/callback")
    r1 = client.get("/api/v1/oauth/threads/status")
    assert r1.status_code == 200
    assert r1.json()["redirect_uri_is_https"] is False
    assert r1.json()["ready_for_live_oauth"] is False

    # HTTPS redirect_uri passes preflight
    _seed_meta_config(db_session, redirect_uri="https://demo.example.com/api/v1/oauth/threads/callback")
    r2 = client.get("/api/v1/oauth/threads/status")
    assert r2.status_code == 200
    assert r2.json()["ready_for_live_oauth"] is True
    assert r2.json()["missing_items"] == []


def test_oauth_start_callback_token_exchange_and_replay_protection(client, db_session, monkeypatch):
    threads_oauth.reset_oauth_states()
    _seed_meta_config(db_session)

    # Start OAuth flow
    r_start = client.post(
        "/api/v1/oauth/threads/start",
        json={
            "brand_id": "duet-us",
            "role": "日常号",
            "timezone": "America/Los_Angeles",
            "schedule_config": {
                "posts_per_day": 2,
                "window_start": "18:00",
                "window_end": "20:00",
                "randomize_in_window": True,
            },
        },
    )
    assert r_start.status_code == 200, r_start.text
    start_data = r_start.json()
    assert start_data["authorize_url"].startswith("https://threads.net/oauth/authorize?")
    state = start_data["state"]

    # Mock Meta Graph API calls
    monkeypatch.setattr(
        threads_oauth,
        "exchange_code_for_short_token",
        lambda code, **kw: {"access_token": "short_tok_abc", "user_id": "999"},
    )
    monkeypatch.setattr(
        threads_oauth,
        "exchange_short_for_long_token",
        lambda short_token, **kw: ("long_tok_60days_xyz", 60 * 86400),
    )
    monkeypatch.setattr(
        threads_oauth,
        "verify_threads_profile",
        lambda token, **kw: {
            "id": "999",
            "username": "oauth_maya",
            "name": "Maya OAuth",
            "threads_profile_picture_url": "https://cdn.example.com/maya.jpg",
        },
    )

    # First callback succeeds and redirects to frontend with oauth=success
    r_cb = client.get(
        "/api/v1/oauth/threads/callback",
        params={"code": "meta_auth_code_123#_", "state": state},
        follow_redirects=False,
    )
    assert r_cb.status_code == 302
    loc = r_cb.headers["location"]
    parsed = urlparse(loc)
    qs = parse_qs(parsed.query)
    assert parsed.path == "/settings/accounts"
    assert qs["oauth"] == ["success"]
    assert qs["handle"] == ["oauth_maya"]
    assert qs["mode"] == ["created"]

    # Verify DB Account & Audit log
    acc = db_session.scalar(select(Account).where(Account.handle == "oauth_maya"))
    assert acc is not None
    assert acc.display_name == "Maya OAuth"
    assert acc.oauth_access_token == "long_tok_60days_xyz"
    assert acc.timezone == "America/Los_Angeles"
    assert acc.schedule_config["posts_per_day"] == 2
    assert acc.tester_invite_status == "已接受"

    log = db_session.scalar(
        select(ApiSelfTestLog).where(ApiSelfTestLog.account_id == acc.id, ApiSelfTestLog.test_type == "oauth_connect")
    )
    assert log is not None and log.passed is True

    # Replaying the exact same state MUST be rejected (single-use anti-replay)
    r_replay = client.get(
        "/api/v1/oauth/threads/callback",
        params={"code": "meta_auth_code_123", "state": state},
        follow_redirects=False,
    )
    assert r_replay.status_code == 302
    qs_replay = parse_qs(urlparse(r_replay.headers["location"]).query)
    assert qs_replay["oauth"] == ["error"]


def test_oauth_reauth_updates_existing_account_in_place(client, db_session, monkeypatch):
    threads_oauth.reset_oauth_states()
    _seed_meta_config(db_session)

    existing = Account(
        handle="old_handle",
        display_name="Old Name",
        oauth_access_token="expired_tok",
        timezone="America/New_York",
    )
    db_session.add(existing)
    db_session.commit()

    r_start = client.post(
        "/api/v1/oauth/threads/start",
        json={"account_id": existing.id, "timezone": "America/New_York"},
    )
    assert r_start.status_code == 200
    state = r_start.json()["state"]

    monkeypatch.setattr(threads_oauth, "exchange_code_for_short_token", lambda code, **kw: {"access_token": "s"})
    monkeypatch.setattr(threads_oauth, "exchange_short_for_long_token", lambda st, **kw: ("refreshed_long_tok", 5184000))
    monkeypatch.setattr(
        threads_oauth,
        "verify_threads_profile",
        lambda token, **kw: {"username": "old_handle", "name": "Updated Name"},
    )

    r_cb = client.get(
        "/api/v1/oauth/threads/callback",
        params={"code": "reauth_code", "state": state},
        follow_redirects=False,
    )
    assert r_cb.status_code == 302
    qs = parse_qs(urlparse(r_cb.headers["location"]).query)
    assert qs["oauth"] == ["success"]
    assert qs["mode"] == ["updated"]

    db_session.expire_all()
    refreshed = db_session.get(Account, existing.id)
    assert refreshed is not None
    assert refreshed.oauth_access_token == "refreshed_long_tok"
    assert refreshed.display_name == "Updated Name"


def test_oauth_mock_complete_dry_run_only_and_sanitizer(client, monkeypatch):
    monkeypatch.setattr(settings, "threads_publish_dry_run", True)
    r_ok = client.post(
        "/api/v1/oauth/threads/mock-complete",
        json={"handle": "@demo_oauth_user", "display_name": "Demo OAuth", "role": "日常号"},
    )
    assert r_ok.status_code == 200, r_ok.text
    assert r_ok.json()["handle"] == "demo_oauth_user"
    assert r_ok.json()["token_expires_in_days"] == 60

    monkeypatch.setattr(settings, "threads_publish_dry_run", False)
    r_blocked = client.post(
        "/api/v1/oauth/threads/mock-complete",
        json={"handle": "live_blocked_user"},
    )
    assert r_blocked.status_code == 400

    # Verify error sanitizer strips client_secret, access_token, and code
    leaked = "GET https://graph.threads.net/access_token?client_secret=SEC123&access_token=TOK456&code=CODE789"
    cleaned = sanitize_error_message(leaked)
    assert "SEC123" not in cleaned
    assert "TOK456" not in cleaned
    assert "CODE789" not in cleaned
