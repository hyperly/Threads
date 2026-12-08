"""Append-only structured audit logger with automatic credential/secret redaction."""

from __future__ import annotations

from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from app.core.security import AuthUser
from app.models.audit import AuditLog

_SENSITIVE_KEY_FRAGMENTS = (
    "token",
    "secret",
    "password",
    "api_key",
    "raw_key",
    "key_hash",
    "authorization",
    "cookie",
)


def redact_audit_payload(payload: Any) -> Any:
    """Recursively mask any credential/secret fields so audit logs never store raw tokens or keys."""
    if payload is None:
        return None
    if isinstance(payload, dict):
        cleaned: dict[str, Any] = {}
        for k, v in payload.items():
            key_lower = str(k).lower()
            if any(frag in key_lower for frag in _SENSITIVE_KEY_FRAGMENTS):
                cleaned[k] = "***CHANGED***" if v not in (None, "") else None
            else:
                cleaned[k] = redact_audit_payload(v)
        return cleaned
    if isinstance(payload, list):
        return [redact_audit_payload(item) for item in payload]
    return payload


def _infer_actor_type(actor: AuthUser | None) -> str:
    if actor is None:
        return "system"
    if actor.id.startswith("apikey:") or actor.id == "api-key":
        return "api_key"
    if actor.id in {"system", "scheduler"}:
        return "system"
    return "user"


def record_audit_event(
    db: Session,
    *,
    actor: AuthUser | None,
    action: str,
    resource_type: str,
    resource_id: str = "",
    summary: str = "",
    status: str = "success",
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    request: Request | None = None,
    commit: bool = False,
) -> AuditLog:
    """Append an immutable AuditLog entry scoped to the current tenant+workspace."""
    ip = None
    ua = None
    req_id = None
    if request is not None:
        ip = request.client.host if request.client else None
        ua = (request.headers.get("user-agent") or "")[:256] or None
        req_id = (request.headers.get("x-request-id") or "")[:64] or None

    row = AuditLog(
        actor_user_id=actor.id if actor is not None else None,
        actor_username=actor.username if actor is not None else "system",
        actor_type=_infer_actor_type(actor),
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id or ""),
        status=status,
        summary=summary or f"{action} on {resource_type}:{resource_id}",
        before_data=redact_audit_payload(before),
        after_data=redact_audit_payload(after),
        ip_address=ip,
        user_agent=ua,
        request_id=req_id,
    )
    if actor is not None:
        row.tenant_id = actor.tenant_id
        row.workspace_id = actor.workspace_id

    db.add(row)
    if commit:
        db.commit()
    return row
