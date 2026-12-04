from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.v1.router import api_router
from app.core.config import settings
from app.services.scheduler import scheduler


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if settings.enable_background_scheduler:
        scheduler.start()
    try:
        yield
    finally:
        scheduler.stop()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Threads Content Core System (PRD-v5.1 Backend)",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

assets_dir = Path(settings.rendered_assets_dir)
assets_dir.mkdir(parents=True, exist_ok=True)
app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

app.include_router(api_router)


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok", "version": settings.app_version}


@app.get("/api/v1/system/scheduler-status", tags=["system"])
def get_scheduler_status() -> dict:
    """查询后台定时调度器运行状态与最近一次执行汇总。"""
    return scheduler.status()
