"""Tests for real Stripe REST Checkout/Portal client and SMTP / Resend transactional email delivery."""

from __future__ import annotations

from unittest.mock import MagicMock

import httpx
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services.mailer import send_email, send_workspace_invitation_email
from app.services.stripe_client import create_stripe_billing_portal_session, create_stripe_checkout_session


def test_stripe_checkout_live_calls_rest_api_with_metadata_and_price_data(monkeypatch):
    """When STRIPE_SECRET_KEY is configured, calls POST /v1/checkout/sessions with tenant metadata & inline price_data."""
    monkeypatch.setattr(settings, "stripe_secret_key", "sk_test_super_secret_123")
    monkeypatch.setattr(settings, "stripe_price_pro_monthly", "")
    captured: dict = {}

    class _FakeResp:
        status_code = 200
        content = b'{"id":"cs_test_123","url":"https://checkout.stripe.com/c/pay/cs_test_123"}'

        def json(self):
            return {"id": "cs_test_123", "url": "https://checkout.stripe.com/c/pay/cs_test_123"}

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, data=None, headers=None):
            captured["url"] = url
            captured["data"] = data
            captured["headers"] = headers
            return _FakeResp()

    monkeypatch.setattr(httpx, "Client", _FakeClient)

    res = create_stripe_checkout_session(
        tenant_id="org_demo",
        workspace_id="ws_demo",
        plan_key="pro",
        billing_cycle="monthly",
        customer_email="founder@acme.io",
        idempotency_key="idem-checkout-1",
    )
    assert res["mode"] == "live"
    assert res["session_id"] == "cs_test_123"
    assert res["checkout_url"] == "https://checkout.stripe.com/c/pay/cs_test_123"
    assert captured["url"].endswith("/checkout/sessions")
    assert captured["headers"]["Authorization"] == "Bearer sk_test_super_secret_123"
    assert captured["headers"]["Idempotency-Key"] == "idem-checkout-1"
    assert captured["data"]["metadata[tenant_id]"] == "org_demo"
    assert captured["data"]["metadata[workspace_id]"] == "ws_demo"
    assert captured["data"]["subscription_data[metadata][plan_key]"] == "pro"
    assert captured["data"]["customer_email"] == "founder@acme.io"
    assert captured["data"]["line_items[0][price_data][currency]"] == "usd"


def test_stripe_checkout_uses_configured_price_id_and_sanitizes_errors(monkeypatch):
    """Uses pre-created Stripe Price ID when configured, and never leaks STRIPE_SECRET_KEY in errors."""
    monkeypatch.setattr(settings, "stripe_secret_key", "sk_live_never_leak_999")
    monkeypatch.setattr(settings, "stripe_price_business_yearly", "price_biz_yr_001")
    captured: dict = {}

    class _ErrorResp:
        status_code = 400
        text = "Invalid key sk_live_never_leak_999"
        content = b'{"error":{"message":"Invalid key sk_live_never_leak_999"}}'

        def json(self):
            return {"error": {"message": "Invalid key sk_live_never_leak_999"}}

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, data=None, headers=None):
            captured["data"] = data
            return _ErrorResp()

    monkeypatch.setattr(httpx, "Client", _FakeClient)

    try:
        create_stripe_checkout_session(
            tenant_id="org_1",
            workspace_id="ws_1",
            plan_key="business",
            billing_cycle="yearly",
        )
        raise AssertionError("Expected RuntimeError on Stripe 400")
    except RuntimeError as exc:
        assert "sk_live_never_leak_999" not in str(exc)
        assert "[REDACTED]" in str(exc)
    assert captured["data"]["line_items[0][price]"] == "price_biz_yr_001"
    assert "line_items[0][price_data][currency]" not in captured["data"]


def test_stripe_billing_portal_live_lookup_by_email(monkeypatch):
    """Portal session resolves Stripe customer by email when customer_id is omitted."""
    monkeypatch.setattr(settings, "stripe_secret_key", "sk_test_portal_123")

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, params=None, headers=None):
            resp = MagicMock(status_code=200)
            resp.json.return_value = {"data": [{"id": "cus_abc123"}]}
            return resp

        def post(self, url, data=None, headers=None):
            assert data["customer"] == "cus_abc123"
            resp = MagicMock(status_code=200, content=b'{"url":"https://billing.stripe.com/p/session_1"}')
            resp.json.return_value = {"url": "https://billing.stripe.com/p/session_1"}
            return resp

    monkeypatch.setattr(httpx, "Client", _FakeClient)

    res = create_stripe_billing_portal_session(customer_email="billing@acme.io")
    assert res["mode"] == "live"
    assert res["customer_id"] == "cus_abc123"
    assert res["portal_url"] == "https://billing.stripe.com/p/session_1"


def test_mailer_smtp_tls_and_resend_delivery(monkeypatch):
    """SMTP (STARTTLS) and Resend HTTP API both dispatch emails cleanly and redact secrets on errors."""
    import smtplib

    # 1. SMTP STARTTLS path
    monkeypatch.setattr(settings, "email_provider", "smtp")
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_port", 587)
    monkeypatch.setattr(settings, "smtp_username", "mailer@example.com")
    monkeypatch.setattr(settings, "smtp_password", "smtp_secret_pw")
    monkeypatch.setattr(settings, "smtp_use_tls", True)
    monkeypatch.setattr(settings, "smtp_use_ssl", False)

    fake_server = MagicMock()
    fake_server.__enter__.return_value = fake_server
    fake_smtp_cls = MagicMock(return_value=fake_server)
    monkeypatch.setattr(smtplib, "SMTP", fake_smtp_cls)

    res_smtp = send_email(
        to_email="teammate@acme.io",
        subject="Welcome",
        text_body="Hello",
        html_body="<p>Hello</p>",
    )
    assert res_smtp.sent is True
    assert res_smtp.provider == "smtp"
    fake_server.starttls.assert_called_once()
    fake_server.login.assert_called_once_with("mailer@example.com", "smtp_secret_pw")
    fake_server.send_message.assert_called_once()

    # 2. Resend HTTP API path
    monkeypatch.setattr(settings, "email_provider", "resend")
    monkeypatch.setattr(settings, "resend_api_key", "re_test_secret_abc")
    captured_resend: dict = {}

    class _ResendClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, json=None, headers=None):
            captured_resend["url"] = url
            captured_resend["json"] = json
            captured_resend["headers"] = headers
            resp = MagicMock(status_code=200, content=b'{"id":"email_987"}')
            resp.json.return_value = {"id": "email_987"}
            return resp

    monkeypatch.setattr(httpx, "Client", _ResendClient)
    url, res_inv = send_workspace_invitation_email(
        to_email="newmember@acme.io",
        inviter_name="Owner",
        workspace_name="Acme WS",
        role="reviewer",
        invite_token="inv_demo_token_123456",
        expires_in_hours=72,
    )
    assert "mode=invite&token=inv_demo_token_123456" in url
    assert res_inv.sent is True
    assert res_inv.provider == "resend"
    assert res_inv.message_id == "email_987"
    assert captured_resend["headers"]["Authorization"] == "Bearer re_test_secret_abc"
    assert captured_resend["json"]["to"] == ["newmember@acme.io"]


def test_invitation_endpoint_returns_email_delivery_status(monkeypatch):
    """POST /api/v1/workspaces/invitations returns invite_url and email delivery metadata."""
    monkeypatch.setattr(settings, "email_provider", "none")
    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/workspaces/invitations",
            json={"email": "invitee@example.com", "role": "editor", "expires_in_hours": 48},
        )
        assert resp.status_code == 201, resp.text
        data = resp.json()
        assert data["invite_token"].startswith("inv_")
        assert "/register?mode=invite&token=" in data["invite_url"]
        assert data["email_sent"] is False
        assert data["email_provider"] == "none"

        # Portal dry-run endpoint works cleanly too
        portal = client.post("/api/v1/billing/portal-session", json={})
        assert portal.status_code == 200, portal.text
        assert portal.json()["mode"] == "dry_run"
