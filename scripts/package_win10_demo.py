"""Package Threads Content Core SaaS (v0.4.0) for Windows 10 demo deployment.

Produces:
  dist/Threads-SaaS-v0.4-win10-demo/
  dist/Threads-SaaS-v0.4-win10-demo.zip

Safety guarantees:
  - Never copies live backend/.env (writes clean Mock + Dry-Run .env & .env.example)
  - Uses sqlite3.backup() + scrubs oauth_access_token, threads_app_secret, BYOK keys,
    API keys, user_sessions, and oauth_states from packaged threads_core.db
  - Bundles Next.js standalone runtime (zero `npm install` needed on target Windows 10 PC)
"""

from __future__ import annotations

import shutil
import sqlite3
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST_DIR = ROOT / "dist"
PKG_NAME = "Threads-SaaS-v0.4-win10-demo"
STAGE_DIR = DIST_DIR / PKG_NAME
ZIP_PATH = DIST_DIR / f"{PKG_NAME}.zip"


IGNORE_PATTERNS = shutil.ignore_patterns(
    "__pycache__",
    "*.pyc",
    "*.pyo",
    ".pytest_cache",
    ".env",
    ".env.local",
    "*.log",
    ".DS_Store",
)


DEMO_ENV_CONTENT = """# Windows 10 Demo Safe Configuration (Offline Mock LLM + Dry-Run Publishing)
ENVIRONMENT=development
DATABASE_URL=sqlite:///./threads_core.db
REDIS_ENABLED=false

# Switch to real DeepSeek / OpenAI by setting LLM_PROVIDER=openai and LLM_API_KEY=...
LLM_PROVIDER=mock
LLM_API_KEY=
LLM_BASE_URL=https://api.deepseek.com/v1
LLM_MODEL=deepseek-chat

# Keep true during demos to prevent accidental real Threads posts
THREADS_PUBLISH_DRY_RUN=true
THREADS_TEST_HANDLE=demo_account
THREADS_ACCESS_TOKEN=

ASSET_STORAGE_BACKEND=local
PUBLIC_API_BASE_URL=http://127.0.0.1:8001

ENABLE_BACKGROUND_SCHEDULER=true
SCHEDULER_INTERVAL_SECONDS=30

APP_ENCRYPTION_KEY=threads-core-local-dev-encryption-key-change-in-prod
CORS_ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
FRONTEND_BASE_URL=http://127.0.0.1:3000
RATE_LIMIT_ENABLED=true

# Set API_AUTH_ENABLED=true to demo real login/registration & 2-role RBAC enforcement
API_AUTH_ENABLED=false
CSRF_PROTECTION_ENABLED=false
API_ADMIN_USERNAME=admin
API_ADMIN_PASSWORD=
API_SESSION_SECRET=

# Demo unlock key for /platform console
PLATFORM_ADMIN_SECRET=dev-platform-ops-2026
"""


INSTALL_BAT = """@echo off
chcp 65001 >nul
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\\" set "ROOT=%ROOT:~0,-1%"

echo ============================================================
echo   Threads Content Core SaaS - Windows 10 Backend Installer
echo ============================================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python not found in PATH.
    echo Please install Python 3.11+ ^(64-bit^) from https://www.python.org/downloads/
    echo Make sure to check "Add Python to PATH" during installation.
    pause
    exit /b 1
)

for /f "tokens=*" %%v in ('python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}')"') do set "PYVER=%%v"
echo [OK] Detected Python %PYVER%

python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
if errorlevel 1 (
    echo [ERROR] Python 3.11+ is required ^(current: %PYVER%^).
    pause
    exit /b 1
)

where node >nul 2>nul
if errorlevel 1 (
    echo [WARN] Node.js not found in PATH. Frontend requires Node.js 18+ ^(LTS^).
    echo        Download: https://nodejs.org/
) else (
    for /f "tokens=*" %%n in ('node -v') do echo [OK] Detected Node.js %%n
)

if not exist "%ROOT%\\.venv\\Scripts\\python.exe" (
    echo.
    echo [1/4] Creating Python virtual environment ^(.venv^)...
    python -m venv "%ROOT%\\.venv"
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
) else (
    echo [1/4] Virtual environment ^(.venv^) already exists, reusing...
)

echo.
echo [2/4] Installing backend dependencies...
"%ROOT%\\.venv\\Scripts\\python.exe" -m pip install --upgrade pip -i https://pypi.tuna.tsinghua.edu.cn/simple >nul 2>nul
"%ROOT%\\.venv\\Scripts\\python.exe" -m pip install -r "%ROOT%\\backend\\requirements.txt" -i https://pypi.tuna.tsinghua.edu.cn/simple
if errorlevel 1 (
    echo [WARN] Mirror install failed, retrying with official PyPI...
    "%ROOT%\\.venv\\Scripts\\python.exe" -m pip install -r "%ROOT%\\backend\\requirements.txt"
    if errorlevel 1 (
        echo [ERROR] Dependency installation failed. Check internet connection.
        pause
        exit /b 1
    )
)

echo.
echo [3/4] Verifying core modules and database migrations...
"%ROOT%\\.venv\\Scripts\\python.exe" -c "import fastapi, uvicorn, sqlalchemy, alembic, PIL, cryptography, httpx; print('[OK] All backend dependencies verified.')"
if errorlevel 1 (
    echo [ERROR] Module verification failed.
    pause
    exit /b 1
)

pushd "%ROOT%\\backend"
"%ROOT%\\.venv\\Scripts\\alembic.exe" upgrade head
if errorlevel 1 (
    popd
    echo [ERROR] Alembic migration check failed.
    pause
    exit /b 1
)
popd

echo.
echo [4/4] Checking configuration file...
if not exist "%ROOT%\\backend\\.env" (
    copy /Y "%ROOT%\\backend\\.env.example" "%ROOT%\\backend\\.env" >nul
    echo [OK] Created default backend\\.env ^(safe offline demo mode^).
) else (
    echo [OK] backend\\.env ready.
)

echo.
echo ============================================================
echo   Installation complete! Run 2_start_demo.bat to launch.
echo ============================================================
pause
"""


START_BAT = """@echo off
chcp 65001 >nul
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\\" set "ROOT=%ROOT:~0,-1%"

echo ============================================================
echo   Threads Content Core SaaS - Starting Demo System
echo ============================================================
echo.

if not exist "%ROOT%\\.venv\\Scripts\\uvicorn.exe" (
    echo [ERROR] Backend environment not installed yet.
    echo Please run 1_install_backend.bat first.
    pause
    exit /b 1
)

where node >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Node.js not found in PATH. Please install Node.js 18+ ^(LTS^).
    pause
    exit /b 1
)

if not exist "%ROOT%\\backend\\.env" (
    copy /Y "%ROOT%\\backend\\.env.example" "%ROOT%\\backend\\.env" >nul
)

echo [1/3] Starting FastAPI Backend ^(http://127.0.0.1:8001^)...
pushd "%ROOT%\\backend"
start "Threads-Backend-8001" cmd /k "..\\.venv\\Scripts\\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001"
popd

echo [2/3] Starting Next.js Frontend ^(http://127.0.0.1:3000^)...
pushd "%ROOT%\\frontend"
set "PORT=3000"
set "HOSTNAME=127.0.0.1"
start "Threads-Frontend-3000" cmd /k "node server.js"
popd

echo [3/3] Waiting for services to become ready...
powershell -NoProfile -Command "$ok=$false; for($i=0;$i -lt 25;$i++){ try { $r=Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8001/health -TimeoutSec 2; $f=Invoke-WebRequest -UseBasicParsing http://127.0.0.1:3000/ -TimeoutSec 2; if($r.StatusCode -eq 200 -and $f.StatusCode -eq 200){ $ok=$true; break } } catch {}; Start-Sleep -Milliseconds 700 }; if($ok){ Write-Host '[OK] Backend & Frontend are healthy!' } else { Write-Host '[WARN] Services still warming up; check the launched terminal windows.' }"

start "" "http://127.0.0.1:3000"

echo.
echo ============================================================
echo   Demo Console   : http://127.0.0.1:3000
echo   Backend API    : http://127.0.0.1:8001/docs
echo   Platform Key   : dev-platform-ops-2026 ^(for /platform^)
echo   Stop System    : Run 3_stop_demo.bat
echo ============================================================
pause
"""


STOP_BAT = """@echo off
chcp 65001 >nul
echo ============================================================
echo   Threads Content Core SaaS - Stopping Demo System
echo ============================================================
powershell -NoProfile -Command "foreach($p in @(8001, 3000)){ $conns = Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue; foreach($c in $conns){ Write-Host ('Stopping PID ' + $c.OwningProcess + ' on port ' + $p); Stop-Process -Id $c.OwningProcess -Force -ErrorAction SilentlyContinue } }"
echo [OK] Services on ports 8001 and 3000 have been stopped.
pause
"""


README_MD = """# Threads 内容运营核心系统（SaaS 版）— Windows 10 演示部署指南

本发布包为 **Windows 10 一键演示包（v0.4.0 SaaS 版）**，内置预构建的 Next.js 独立前端（无需在演示机执行 `npm install` 或 `npm run build`）以及已完成全套 SaaS 表结构迁移（`0014_platform_ops_and_compliance`）与示例数据的 SQLite 数据库。

---

## 1. 演示机前置环境（仅需安装两项）

| 依赖 | 版本要求 | 下载地址 | 安装注意点 |
| :--- | :--- | :--- | :--- |
| **Python** | 3.11 ~ 3.14（64 位） | https://www.python.org/downloads/ | 安装界面务必勾选 **Add Python to PATH** |
| **Node.js** | 18 LTS 或 20/22/24 LTS | https://nodejs.org/ | 默认下一步安装即可 |

> 说明：演示模式默认使用本地 SQLite（`backend/threads_core.db`），**无需安装 PostgreSQL、Redis 或 Docker**。

---

## 2. 三步启动演示

1. **解压**本压缩包到任意无中文/无空格路径（推荐 `C:\\Threads-Demo`）。
2. **首次安装后端依赖**：双击运行 `1_install_backend.bat`（自动创建 `.venv`、安装 FastAPI / SQLAlchemy / Pillow / Cryptography / HTTPX 并校验数据库迁移）。
3. **启动系统**：双击运行 `2_start_demo.bat`，会自动拉起后端（`127.0.0.1:8001`）和前端（`127.0.0.1:3000`），就绪后自动打开浏览器访问 **`http://127.0.0.1:3000`**。
4. **停止系统**：演示结束后双击运行 `3_stop_demo.bat`。

---

## 3. 演示模式与 SaaS 全能力切换

默认配置（`backend/.env`）处于**安全离线演示模式**：
- `LLM_PROVIDER=mock`：使用内置确定性规则引擎生成与润色，零 API 费用、断网也可演示全链路；
- `THREADS_PUBLISH_DRY_RUN=true`：发布演练保护，不会向真实 Threads 账号发帖；
- `PLATFORM_ADMIN_SECRET=dev-platform-ops-2026`：可直接解锁 `/platform` 平台运营后台。

### A. 如需在演示现场接入真实大模型：
用记事本打开 `backend\\.env`，修改以下两行后重启 `2_start_demo.bat`（或在前端 `/settings/llm` 配置租户 BYOK 密钥）：
```env
LLM_PROVIDER=openai
LLM_API_KEY=你的_API_Key
```

### B. 如需现场演示强制登录与双角色（管理员 / 内容运营）隔离：
修改 `backend\\.env` 中 `API_AUTH_ENABLED=true`，重启后系统会弹出登录 / 注册 / 接受邀请门禁，使用首次注册或 `/settings/members` 创建的不同角色账号即可现场演示权限边界（如：内容运营不可复核案例库与账号凭据，但可自主复核一般帖子发放与回复）。

---

## 4. 推荐演示动线（核心页面一览）

| 页面路径 | 演示亮点 |
| :--- | :--- |
| `/` | 今日概览、待审待发待办、账号健康与 PR 配比；新注册空白工作区自动展示 4 步新手引导条 |
| `/studio` | 异步创作台：选择品牌/人设/题材，`202` 异步队列 + SSE 实时阶段进度条，顶栏展示当前 LLM 路由 |
| `/review` | 三栏人工审核台：参考案例溯源 / Threads 预览 / L1–L4 自动质检、局部重生成与 `RV-1/RV-3` 门禁 |
| `/schedule` | 分账号本地时区排期泳道日历、智能随机推荐时段、演练/立即发帖 |
| `/inbox` | 已发帖评论同步、质疑检测、AI 回复草稿审核发送与安全删帖 |
| `/library/cases` | 案例库（106 条）：100 条活跃库容监控、CL-1 机检、人工归档恢复（管理员复核专属） |
| `/register` | 新租户自助开通（14 天试用）或凭一次性 72h 令牌加入工作区（配合顶部工作区切换器可现场对比零数据隔离） |
| `/settings/organization` | 组织治理（`dry_run_mode` / 四眼原则）、BYO Meta App、API Key、团队邀请、24h 客服授权与 GDPR 导出 |
| `/settings/llm` | 多厂商合规模型路由（OpenAI / Anthropic / Azure / DeepSeek）、BYOK 加密密钥、预算上限与提示词版本 |
| `/settings/billing` | 4 档商业套餐、14 天试用倒计时横幅、实时配额仪表盘、Stripe Checkout 结账与账单门户 |
| `/settings/members` | 精简双角色管理：**管理员 (`admin`)** 与 **内容运营 (`operator`)** |
| `/settings/audit` | 独立不可变防篡改安全审计事件流（`Before/After Diff` 脱敏展示）与 SIEM CSV 一键导出 |
| `/platform` | 平台运营后台（解锁密钥 `dev-platform-ops-2026`）：全局急停开关、租户启停、Feature Flags、失败任务重试与 Prometheus 指标 |

---

## 5. 完整文档

详细的多用户隔离机制与端到端发帖流程说明，请查看包内：
- `doc\\SYSTEM_MANUAL.md`
- `doc\\软件架构说明书-v5.1.md`
"""


def _write_crlf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = text.replace("\r\n", "\n").replace("\n", "\r\n")
    path.write_bytes(normalized.encode("utf-8"))


def _backup_and_sanitize_sqlite(src_db: Path, dst_db: Path) -> None:
    src_conn = sqlite3.connect(str(src_db))
    dst_conn = sqlite3.connect(str(dst_db))
    try:
        src_conn.backup(dst_conn)
        cur = dst_conn.cursor()
        tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")}

        def clear_col(table: str, col: str) -> None:
            if table in tables:
                cols = {r[1] for r in cur.execute(f"PRAGMA table_info({table})")}
                if col in cols:
                    cur.execute(f"UPDATE {table} SET {col} = ''")

        clear_col("accounts", "oauth_access_token")
        clear_col("meta_app_configs", "threads_app_secret")
        clear_col("tenant_meta_apps", "threads_app_secret")
        clear_col("tenant_llm_configs", "api_key_encrypted")

        for transient in ("user_sessions", "oauth_states", "api_keys"):
            if transient in tables:
                cur.execute(f"DELETE FROM {transient}")

        dst_conn.commit()
    finally:
        dst_conn.close()
        src_conn.close()


def main() -> None:
    if STAGE_DIR.exists():
        shutil.rmtree(STAGE_DIR)
    if ZIP_PATH.exists():
        ZIP_PATH.unlink()
    STAGE_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Backend
    backend_dst = STAGE_DIR / "backend"
    backend_dst.mkdir(parents=True, exist_ok=True)
    for item in ["app", "alembic", "rendered_assets", "alembic.ini", "pyproject.toml", "requirements.txt", ".env.example"]:
        src = ROOT / "backend" / item
        dst = backend_dst / item
        if src.is_dir():
            shutil.copytree(src, dst, ignore=IGNORE_PATTERNS)
        elif src.is_file():
            shutil.copy2(src, dst)

    # Write clean safe demo .env
    _write_crlf(backend_dst / ".env", DEMO_ENV_CONTENT)

    # Snapshot and sanitize SQLite demo database cleanly (safe even while server is running)
    db_src = ROOT / "backend" / "threads_core.db"
    db_dst = backend_dst / "threads_core.db"
    _backup_and_sanitize_sqlite(db_src, db_dst)

    # 2. Frontend (Next.js standalone bundle)
    standalone_src = ROOT / "frontend" / ".next" / "standalone"
    static_src = ROOT / "frontend" / ".next" / "static"
    public_src = ROOT / "frontend" / "public"
    if not (standalone_src / "server.js").exists():
        raise FileNotFoundError(f"Missing Next.js standalone build at {standalone_src}")

    frontend_dst = STAGE_DIR / "frontend"
    shutil.copytree(standalone_src, frontend_dst, ignore=IGNORE_PATTERNS)
    if static_src.exists():
        shutil.copytree(static_src, frontend_dst / ".next" / "static", dirs_exist_ok=True)
    if public_src.exists():
        shutil.copytree(public_src, frontend_dst / "public", dirs_exist_ok=True)

    # 3. Docs & seed reference
    doc_dst = STAGE_DIR / "doc"
    doc_dst.mkdir(parents=True, exist_ok=True)
    for doc_name in ("SYSTEM_MANUAL.md", "软件架构说明书-v5.1.md"):
        doc_path = ROOT / "doc" / doc_name
        if doc_path.exists():
            shutil.copy2(doc_path, doc_dst / doc_name)

    seed_src = ROOT / "case-library" / "seed-v1"
    if seed_src.exists():
        shutil.copytree(seed_src, STAGE_DIR / "case-library" / "seed-v1", ignore=IGNORE_PATTERNS)

    # 4. Windows 10 scripts & README
    _write_crlf(STAGE_DIR / "1_install_backend.bat", INSTALL_BAT)
    _write_crlf(STAGE_DIR / "2_start_demo.bat", START_BAT)
    _write_crlf(STAGE_DIR / "3_stop_demo.bat", STOP_BAT)
    (STAGE_DIR / "README-Windows10部署说明.md").write_text(README_MD, encoding="utf-8")

    # 5. Compress to zip
    file_count = 0
    with zipfile.ZipFile(ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for path in sorted(STAGE_DIR.rglob("*")):
            if path.is_file():
                arcname = f"{PKG_NAME}/{path.relative_to(STAGE_DIR).as_posix()}"
                zf.write(path, arcname)
                file_count += 1

    size_mb = ZIP_PATH.stat().st_size / (1024 * 1024)
    print(f"[OK] Packaged {file_count} files -> {ZIP_PATH} ({size_mb:.2f} MB)")


if __name__ == "__main__":
    main()
