"""Phase 5 Observability: structured JSON logs, global secret-redacting logging.Filter, request context, and metrics."""

from __future__ import annotations

import contextvars
import json
import logging
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

# Per-request correlation contextvars propagated into structured JSON logs
ctx_request_id: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="")
ctx_tenant_id: contextvars.ContextVar[str] = contextvars.ContextVar("tenant_id", default="")
ctx_workspace_id: contextvars.ContextVar[str] = contextvars.ContextVar("workspace_id", default="")
ctx_user_id: contextvars.ContextVar[str] = contextvars.ContextVar("user_id", default="")

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(access_token|client_secret|code|password|api_key)=[^&\s'\"\\]+", re.IGNORECASE), r"\1=***"),
    (re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.IGNORECASE), r"\1***"),
    (re.compile(r"\b(sk-[A-Za-z0-9_\-]{8,})\b"), "sk-***"),
    (re.compile(r"\b(thk_[A-Za-z0-9_\-]{8,})\b"), "thk_***"),
    (re.compile(r"\b(whsec_[A-Za-z0-9_\-]{8,})\b"), "whsec_***"),
    (re.compile(r"\b(inv_[A-Za-z0-9_\-]{8,})\b"), "inv_***"),
)


def redact_secrets(text: str) -> str:
    """Scrub tokens, Bearer headers, API keys, webhook secrets, and passwords from arbitrary log strings."""
    out = str(text)
    for pattern, repl in _SECRET_PATTERNS:
        out = pattern.sub(repl, out)
    return out


class SecretRedactingFilter(logging.Filter):
    """Global Python logging.Filter preventing accidental credential leakage in any log record (§2.13)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_secrets(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = {k: redact_secrets(v) if isinstance(v, str) else v for k, v in record.args.items()}
            elif isinstance(record.args, tuple):
                record.args = tuple(redact_secrets(a) if isinstance(a, str) else a for a in record.args)
        return True


class JsonLogFormatter(logging.Formatter):
    """Structured JSON log formatter attaching request_id, tenant_id, workspace_id, and user_id (§2.13)."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_secrets(record.getMessage()),
        }
        req_id = ctx_request_id.get()
        tid = ctx_tenant_id.get()
        wid = ctx_workspace_id.get()
        uid = ctx_user_id.get()
        if req_id:
            payload["request_id"] = req_id
        if tid:
            payload["tenant_id"] = tid
        if wid:
            payload["workspace_id"] = wid
        if uid:
            payload["user_id"] = uid
        if record.exc_info:
            payload["exception"] = redact_secrets(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def configure_structured_logging(*, json_output: bool = False) -> None:
    """Attach SecretRedactingFilter to root logger and optionally enable structured JSON output."""
    root = logging.getLogger()
    if not any(isinstance(f, SecretRedactingFilter) for f in root.filters):
        root.addFilter(SecretRedactingFilter())
    if json_output:
        for handler in root.handlers:
            handler.setFormatter(JsonLogFormatter())
            if not any(isinstance(f, SecretRedactingFilter) for f in handler.filters):
                handler.addFilter(SecretRedactingFilter())


class MetricsCollector:
    """Thread-safe in-process Prometheus-compatible HTTP & business metrics collector."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._http_requests: dict[tuple[str, str, int], int] = {}
        self._http_latency_sum: float = 0.0
        self._http_latency_count: int = 0

    def record_http(self, method: str, path: str, status_code: int, duration_seconds: float) -> None:
        # Collapse UUIDs / IDs in path to keep label cardinality bounded
        norm_path = re.sub(r"/[0-9a-fA-F\-]{16,}", "/:id", path)
        key = (method.upper(), norm_path, int(status_code))
        with self._lock:
            self._http_requests[key] = self._http_requests.get(key, 0) + 1
            self._http_latency_sum += max(0.0, duration_seconds)
            self._http_latency_count += 1

    def render_prometheus(self, extra_gauges: dict[str, float | int] | None = None) -> str:
        lines: list[str] = [
            "# HELP threads_http_requests_total Total HTTP requests handled by API",
            "# TYPE threads_http_requests_total counter",
        ]
        with self._lock:
            for (method, path, code), count in sorted(self._http_requests.items()):
                lines.append(
                    f'threads_http_requests_total{{method="{method}",path="{path}",status="{code}"}} {count}'
                )
            lines.append("# HELP threads_http_request_duration_seconds_sum Total HTTP request duration in seconds")
            lines.append("# TYPE threads_http_request_duration_seconds_sum counter")
            lines.append(f"threads_http_request_duration_seconds_sum {self._http_latency_sum:.6f}")
            lines.append("# HELP threads_http_request_duration_seconds_count Total HTTP request count")
            lines.append("# TYPE threads_http_request_duration_seconds_count counter")
            lines.append(f"threads_http_request_duration_seconds_count {self._http_latency_count}")

        if extra_gauges:
            for name, val in sorted(extra_gauges.items()):
                lines.append(f"# TYPE {name} gauge")
                lines.append(f"{name} {val}")
        return "\n".join(lines) + "\n"


metrics_collector = MetricsCollector()


class ObservabilityMiddleware(BaseHTTPMiddleware):
    """Attach X-Request-ID correlation header, propagate contextvars, and record HTTP metrics."""

    async def dispatch(self, request: Request, call_next):
        req_id = (request.headers.get("X-Request-ID") or "").strip() or f"req_{uuid.uuid4().hex[:16]}"
        tok_req = ctx_request_id.set(req_id)
        tok_tid = ctx_tenant_id.set("")
        tok_wid = ctx_workspace_id.set("")
        tok_uid = ctx_user_id.set("")
        t0 = time.monotonic()
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = req_id
            metrics_collector.record_http(
                request.method,
                request.url.path,
                response.status_code,
                time.monotonic() - t0,
            )
            return response
        finally:
            ctx_request_id.reset(tok_req)
            ctx_tenant_id.reset(tok_tid)
            ctx_workspace_id.reset(tok_wid)
            ctx_user_id.reset(tok_uid)
