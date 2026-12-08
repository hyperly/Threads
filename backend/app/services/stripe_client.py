"""Lightweight zero-SDK Stripe REST API client (Checkout Sessions & Customer Portal).

Uses `httpx` directly against `https://api.stripe.com/v1` with Bearer auth, Idempotency-Key,
and automatic fallback to dry-run preview links when `STRIPE_SECRET_KEY` is not configured.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.core.config import settings
from app.services.billing import ALL_PLANS_CATALOG, PLAN_CATALOG

logger = logging.getLogger("threads.stripe")


def resolve_stripe_price_id(plan_key: str, billing_cycle: str) -> str:
    """Resolve optional pre-created Stripe Price ID (`price_...`) from environment settings."""
    key = (plan_key or "").strip().lower()
    cycle = (billing_cycle or "monthly").strip().lower()
    mapping = {
        ("pro", "monthly"): settings.stripe_price_pro_monthly,
        ("pro", "yearly"): settings.stripe_price_pro_yearly,
        ("business", "monthly"): settings.stripe_price_business_monthly,
        ("business", "yearly"): settings.stripe_price_business_yearly,
        ("enterprise", "monthly"): settings.stripe_price_enterprise_monthly,
        ("enterprise", "yearly"): settings.stripe_price_enterprise_yearly,
    }
    return (mapping.get((key, cycle)) or "").strip()


def _lookup_plan_info(plan_key: str) -> dict[str, Any]:
    if plan_key in ALL_PLANS_CATALOG:
        return ALL_PLANS_CATALOG[plan_key]
    if plan_key in PLAN_CATALOG:
        return PLAN_CATALOG[plan_key]
    return PLAN_CATALOG["pro"]


def _sanitize_stripe_error(raw: str) -> str:
    msg = (raw or "").strip()
    sk = (settings.stripe_secret_key or "").strip()
    if sk and sk in msg:
        msg = msg.replace(sk, "[REDACTED]")
    return msg[:300] or "Stripe API request failed"


def create_stripe_checkout_session(
    *,
    tenant_id: str,
    workspace_id: str,
    plan_key: str,
    billing_cycle: str,
    customer_email: str | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Create a real Stripe Checkout Session when STRIPE_SECRET_KEY is configured, else return dry_run preview."""
    secret_key = (settings.stripe_secret_key or "").strip()
    if not secret_key:
        sep = "&" if "?" in settings.stripe_checkout_success_url else "?"
        return {
            "mode": "dry_run",
            "session_id": None,
            "checkout_url": f"{settings.stripe_checkout_success_url}{sep}plan={plan_key}&cycle={billing_cycle}&mock=1",
            "plan_key": plan_key,
            "billing_cycle": billing_cycle,
            "tenant_id": tenant_id,
            "workspace_id": workspace_id,
        }

    plan_info = _lookup_plan_info(plan_key)
    price_id = resolve_stripe_price_id(plan_key, billing_cycle)
    interval = "year" if billing_cycle == "yearly" else "month"
    monthly_usd = int(plan_info.get("yearly_price_usd" if billing_cycle == "yearly" else "monthly_price_usd", 49))
    unit_amount_cents = max(100, monthly_usd * (12 if billing_cycle == "yearly" else 1) * 100)

    form_data: dict[str, str] = {
        "mode": "subscription",
        "success_url": settings.stripe_checkout_success_url,
        "cancel_url": settings.stripe_checkout_cancel_url,
        "client_reference_id": workspace_id,
        "metadata[tenant_id]": tenant_id,
        "metadata[workspace_id]": workspace_id,
        "metadata[plan_key]": plan_key,
        "metadata[billing_cycle]": billing_cycle,
        "subscription_data[metadata][tenant_id]": tenant_id,
        "subscription_data[metadata][workspace_id]": workspace_id,
        "subscription_data[metadata][plan_key]": plan_key,
        "subscription_data[metadata][billing_cycle]": billing_cycle,
        "line_items[0][quantity]": "1",
    }

    if price_id:
        form_data["line_items[0][price]"] = price_id
    else:
        form_data["line_items[0][price_data][currency]"] = "usd"
        form_data["line_items[0][price_data][unit_amount]"] = str(unit_amount_cents)
        form_data["line_items[0][price_data][recurring][interval]"] = interval
        form_data["line_items[0][price_data][product_data][name]"] = f"Threads Content Core - {plan_info.get('name', plan_key)}"
        if plan_info.get("tagline"):
            form_data["line_items[0][price_data][product_data][description]"] = str(plan_info["tagline"])[:200]

    clean_email = (customer_email or "").strip()
    if clean_email and "@" in clean_email and not clean_email.endswith(".local"):
        form_data["customer_email"] = clean_email

    headers = {
        "Authorization": f"Bearer {secret_key}",
        "Content-Type": "application/x-www-form-urlencoded",
    }
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key[:255]

    base = (settings.stripe_api_base or "https://api.stripe.com/v1").rstrip("/")
    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(f"{base}/checkout/sessions", data=form_data, headers=headers)
    except httpx.HTTPError as exc:
        raise RuntimeError(f"连接 Stripe 接口失败：{_sanitize_stripe_error(str(exc))}") from exc

    try:
        payload = resp.json()
    except Exception as exc:
        raise RuntimeError(f"Stripe 响应解析失败 (HTTP {resp.status_code})") from exc

    if resp.status_code >= 400:
        err_msg = (payload.get("error") or {}).get("message") if isinstance(payload, dict) else resp.text
        raise RuntimeError(f"Stripe Checkout 创建失败 (HTTP {resp.status_code})：{_sanitize_stripe_error(str(err_msg))}")

    checkout_url = str(payload.get("url") or "").strip()
    session_id = str(payload.get("id") or "").strip() or None
    if not checkout_url:
        raise RuntimeError("Stripe Checkout 响应缺少跳转链接 url")

    logger.info("Created Stripe Checkout Session %s for workspace=%s plan=%s", session_id, workspace_id, plan_key)
    return {
        "mode": "live",
        "session_id": session_id,
        "checkout_url": checkout_url,
        "plan_key": plan_key,
        "billing_cycle": billing_cycle,
        "tenant_id": tenant_id,
        "workspace_id": workspace_id,
    }


def create_stripe_billing_portal_session(
    *,
    customer_id: str | None = None,
    customer_email: str | None = None,
    return_url: str | None = None,
) -> dict[str, Any]:
    """Create a Stripe Billing Portal session for self-serve invoice & payment method management."""
    secret_key = (settings.stripe_secret_key or "").strip()
    target_return = (return_url or settings.stripe_portal_return_url or f"{settings.frontend_base_url.rstrip('/')}/settings/billing").strip()

    if not secret_key:
        return {
            "mode": "dry_run",
            "portal_url": f"{target_return}?portal=mock",
            "customer_id": customer_id,
        }

    base = (settings.stripe_api_base or "https://api.stripe.com/v1").rstrip("/")
    headers = {"Authorization": f"Bearer {secret_key}"}
    resolved_customer_id = (customer_id or "").strip()

    try:
        with httpx.Client(timeout=15.0) as client:
            if not resolved_customer_id and customer_email and "@" in customer_email:
                search_resp = client.get(
                    f"{base}/customers",
                    params={"email": customer_email.strip(), "limit": 1},
                    headers=headers,
                )
                if search_resp.status_code < 400:
                    data_list = (search_resp.json() or {}).get("data") or []
                    if data_list:
                        resolved_customer_id = str(data_list[0].get("id") or "").strip()

            if not resolved_customer_id:
                raise RuntimeError("未找到关联的 Stripe 客户记录，请先通过 Stripe 完成首次订阅")

            resp = client.post(
                f"{base}/billing_portal/sessions",
                data={"customer": resolved_customer_id, "return_url": target_return},
                headers={**headers, "Content-Type": "application/x-www-form-urlencoded"},
            )
    except httpx.HTTPError as exc:
        raise RuntimeError(f"连接 Stripe 账单门户失败：{_sanitize_stripe_error(str(exc))}") from exc

    payload = resp.json() if resp.content else {}
    if resp.status_code >= 400:
        err_msg = (payload.get("error") or {}).get("message") if isinstance(payload, dict) else resp.text
        raise RuntimeError(f"Stripe 账单门户创建失败 (HTTP {resp.status_code})：{_sanitize_stripe_error(str(err_msg))}")

    portal_url = str(payload.get("url") or "").strip()
    if not portal_url:
        raise RuntimeError("Stripe Billing Portal 响应缺少跳转链接 url")

    return {
        "mode": "live",
        "portal_url": portal_url,
        "customer_id": resolved_customer_id,
    }
