"""Transactional email delivery service supporting SMTP (TLS/SSL) and Resend HTTP API.

Defaults safely to `EMAIL_PROVIDER=none` in local development (never blocks core flows and never leaks secrets).
"""

from __future__ import annotations

from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr
import html
import logging
import smtplib
from urllib.parse import quote

import httpx

from app.core.config import settings

logger = logging.getLogger("threads.mailer")


@dataclass(frozen=True)
class EmailDeliveryResult:
    sent: bool
    provider: str
    recipient: str
    message_id: str | None = None
    detail: str = ""


def _sanitize_mail_error(raw: str) -> str:
    msg = (raw or "").strip()
    for secret in (settings.smtp_password, settings.resend_api_key):
        s = (secret or "").strip()
        if s and s in msg:
            msg = msg.replace(s, "[REDACTED]")
    return msg[:240] or "Email delivery error"


def _send_via_smtp(
    *,
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str | None = None,
) -> EmailDeliveryResult:
    host = (settings.smtp_host or "").strip()
    if not host:
        return EmailDeliveryResult(
            sent=False,
            provider="smtp",
            recipient=to_email,
            detail="SMTP_HOST 未配置，已跳过自动发信",
        )

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr((settings.email_from_name, settings.email_from_address))
    msg["To"] = to_email
    msg.set_content(text_body, subtype="plain", charset="utf-8")
    if html_body:
        msg.add_alternative(html_body, subtype="html", charset="utf-8")

    port = int(settings.smtp_port or 587)
    use_ssl = bool(settings.smtp_use_ssl) or port == 465
    username = (settings.smtp_username or "").strip()
    password = settings.smtp_password or ""

    try:
        if use_ssl:
            with smtplib.SMTP_SSL(host, port, timeout=15) as server:
                if username:
                    server.login(username, password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=15) as server:
                server.ehlo()
                if settings.smtp_use_tls:
                    server.starttls()
                    server.ehlo()
                if username:
                    server.login(username, password)
                server.send_message(msg)
        logger.info("Sent email via SMTP (%s:%s) to %s", host, port, to_email)
        return EmailDeliveryResult(
            sent=True,
            provider="smtp",
            recipient=to_email,
            detail=f"已通过 SMTP ({host}) 自动发送邮件",
        )
    except Exception as exc:
        err = _sanitize_mail_error(str(exc))
        logger.warning("SMTP delivery failed for %s: %s", to_email, err)
        return EmailDeliveryResult(
            sent=False,
            provider="smtp",
            recipient=to_email,
            detail=f"SMTP 发送失败（请手动复制邀请链接）：{err}",
        )


def _send_via_resend(
    *,
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str | None = None,
) -> EmailDeliveryResult:
    api_key = (settings.resend_api_key or "").strip()
    if not api_key:
        return EmailDeliveryResult(
            sent=False,
            provider="resend",
            recipient=to_email,
            detail="RESEND_API_KEY 未配置，已跳过自动发信",
        )

    base = (settings.resend_api_base or "https://api.resend.com").rstrip("/")
    payload = {
        "from": formataddr((settings.email_from_name, settings.email_from_address)),
        "to": [to_email],
        "subject": subject,
        "text": text_body,
    }
    if html_body:
        payload["html"] = html_body

    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(
                f"{base}/emails",
                json=payload,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            )
        data = resp.json() if resp.content else {}
        if resp.status_code >= 400:
            err = _sanitize_mail_error(str(data.get("message") or resp.text))
            logger.warning("Resend delivery failed for %s (HTTP %s): %s", to_email, resp.status_code, err)
            return EmailDeliveryResult(
                sent=False,
                provider="resend",
                recipient=to_email,
                detail=f"Resend 发送失败 (HTTP {resp.status_code})：{err}",
            )
        msg_id = str(data.get("id") or "").strip() or None
        logger.info("Sent email via Resend (%s) to %s", msg_id, to_email)
        return EmailDeliveryResult(
            sent=True,
            provider="resend",
            recipient=to_email,
            message_id=msg_id,
            detail="已通过 Resend 自动发送邮件",
        )
    except Exception as exc:
        err = _sanitize_mail_error(str(exc))
        logger.warning("Resend delivery error for %s: %s", to_email, err)
        return EmailDeliveryResult(
            sent=False,
            provider="resend",
            recipient=to_email,
            detail=f"Resend 发送异常（请手动复制邀请链接）：{err}",
        )


def send_email(
    *,
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str | None = None,
) -> EmailDeliveryResult:
    """Dispatch a transactional email using the configured EMAIL_PROVIDER (none | smtp | resend)."""
    provider = (settings.email_provider or "none").strip().lower()
    if provider == "smtp":
        return _send_via_smtp(to_email=to_email, subject=subject, text_body=text_body, html_body=html_body)
    if provider == "resend":
        return _send_via_resend(to_email=to_email, subject=subject, text_body=text_body, html_body=html_body)
    return EmailDeliveryResult(
        sent=False,
        provider="none",
        recipient=to_email,
        detail="未启用自动发信（EMAIL_PROVIDER=none），请复制下方一次性邀请链接手动发送",
    )


def build_invitation_url(invite_token: str) -> str:
    base = (settings.frontend_base_url or "http://localhost:3000").rstrip("/")
    return f"{base}/register?mode=invite&token={quote(invite_token, safe='')}"


def send_workspace_invitation_email(
    *,
    to_email: str,
    inviter_name: str,
    workspace_name: str,
    role: str,
    invite_token: str,
    expires_in_hours: int,
) -> tuple[str, EmailDeliveryResult]:
    """Build invitation URL and attempt transactional email delivery."""
    invite_url = build_invitation_url(invite_token)
    subject = f"[{settings.email_from_name}] 邀请您加入工作区「{workspace_name}」"
    text_body = (
        f"您好，\n\n"
        f"{inviter_name} 邀请您加入工作区「{workspace_name}」，分配角色：{role}。\n"
        f"请在 {expires_in_hours} 小时内打开以下一次性链接完成账号创建与加入：\n\n"
        f"{invite_url}\n\n"
        f"如果链接无法点击，您也可以在注册页选择「接受邀请」并粘贴令牌：{invite_token}\n"
    )
    safe_ws = html.escape(workspace_name)
    safe_inviter = html.escape(inviter_name)
    safe_role = html.escape(role)
    safe_url = html.escape(invite_url)
    html_body = f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 560px; margin: 0 auto; padding: 24px; color: #0f172a;">
      <h2 style="margin: 0 0 12px; font-size: 18px;">受邀加入工作区：{safe_ws}</h2>
      <p style="margin: 0 0 16px; font-size: 14px; line-height: 1.6; color: #334155;">
        <strong>{safe_inviter}</strong> 邀请您加入 <strong>{safe_ws}</strong>，分配角色为 <code>{safe_role}</code>。
        该一次性链接将在 <strong>{expires_in_hours} 小时</strong>内有效。
      </p>
      <p style="margin: 24px 0;">
        <a href="{safe_url}" style="display: inline-block; background: #4f46e5; color: #ffffff; text-decoration: none; padding: 10px 20px; border-radius: 6px; font-size: 14px; font-weight: 600;">
          接受邀请并加入工作区
        </a>
      </p>
      <p style="margin: 16px 0 0; font-size: 12px; color: #64748b; word-break: break-all;">
        若按钮无法打开，请复制链接到浏览器：{safe_url}
      </p>
    </div>
    """
    result = send_email(to_email=to_email, subject=subject, text_body=text_body, html_body=html_body)
    return invite_url, result
