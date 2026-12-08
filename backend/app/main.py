from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware

from app.api.v1 import platform_ops
from app.api.v1.router import api_router
from app.core.config import settings, validate_production_security
from app.core.observability import ObservabilityMiddleware, configure_structured_logging
from app.core.security import require_auth
from app.services.scheduler import scheduler

configure_structured_logging(json_output=settings.structured_json_logs)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach baseline HTTP security headers and sandbox HTML fallback assets (SEC-02, SEC-09)."""

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if request.url.path.startswith("/assets/") and request.url.path.lower().endswith(".html"):
            response.headers["Content-Security-Policy"] = (
                "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                "img-src 'self' data:; sandbox allow-scripts"
            )
        return response


@asynccontextmanager
async def lifespan(_app: FastAPI):
    validate_production_security()
    if settings.enable_background_scheduler:
        scheduler.start()
    try:
        yield
    finally:
        scheduler.stop()


_is_prod = (settings.environment or "").strip().lower() == "production"

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Threads Content Core System (PRD-v5.1 Backend)",
    docs_url=None if _is_prod else "/docs",
    redoc_url=None if _is_prod else "/redoc",
    openapi_url=None if _is_prod else "/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(ObservabilityMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.get_cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-API-Key",
        "X-CSRF-Token",
        "X-Workspace-Id",
        "Idempotency-Key",
        "X-Platform-Admin-Key",
        "X-Platform-Staff-Email",
    ],
    expose_headers=["X-Total-Count", "X-Request-ID"],
)

assets_dir = Path(settings.rendered_assets_dir)
assets_dir.mkdir(parents=True, exist_ok=True)
app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

app.include_router(api_router)
app.include_router(platform_ops.router, prefix="/api/v1")


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok", "version": settings.app_version}


@app.get("/api/v1/system/scheduler-status", tags=["system"], dependencies=[Depends(require_auth)])
def get_scheduler_status() -> dict:
    """查询后台定时调度器运行状态与最近一次执行汇总。"""
    return scheduler.status()


@app.get("/api/v1/system/runtime-mode", tags=["system"])
def get_runtime_mode() -> dict:
    """返回系统当前发布模式（演练/真实）与非敏感运行信息，供前端顶栏风险显性提示。"""
    llm_live = bool(settings.llm_api_key.strip() and settings.llm_provider != "mock")
    return {
        "publish_dry_run": bool(settings.threads_publish_dry_run),
        "llm_live": llm_live,
        "auth_enabled": bool(settings.api_auth_enabled),
        "environment": settings.environment,
        "app_version": settings.app_version,
        "default_brand_id": settings.default_brand_id,
        "default_market": settings.default_market,
    }
