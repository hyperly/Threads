"""Package Threads Content Core System (v5.1) for Windows 10 demo deployment.

Produces:
  dist/Threads-v5.1-win10-demo/
  dist/Threads-v5.1-win10-demo.zip

Safety guarantees:
  - Never copies live backend/.env (writes clean Mock + Dry-Run .env & .env.example)
  - Sanitizes packaged copy of threads_core.db (clears oauth_access_token & threads_app_secret)
  - Bundles Next.js standalone runtime (zero `npm install` needed on target Windows 10 PC)
"""

from __future__ import annotations

import shutil
import sqlite3
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST_DIR = ROOT / "dist"
PKG_NAME = "Threads-v5.1-win10-demo"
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


INSTALL_BAT = """@echo off
chcp 65001 >nul
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\\" set "ROOT=%ROOT:~0,-1%"

echo ============================================================
echo   Threads Content Core v5.1 - Windows 10 Backend Installer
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
    echo [1/3] Creating Python virtual environment ^(.venv^)...
    python -m venv "%ROOT%\\.venv"
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
) else (
    echo [1/3] Virtual environment ^(.venv^) already exists, reusing...
)

echo.
echo [2/3] Installing backend dependencies...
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
echo [3/3] Verifying core modules...
"%ROOT%\\.venv\\Scripts\\python.exe" -c "import fastapi, uvicorn, sqlalchemy, alembic, PIL, cryptography; print('[OK] All backend dependencies verified.')"
if errorlevel 1 (
    echo [ERROR] Module verification failed.
    pause
    exit /b 1
)

if not exist "%ROOT%\\backend\\.env" (
    copy /Y "%ROOT%\\backend\\.env.example" "%ROOT%\\backend\\.env" >nul
    echo [OK] Created default backend\\.env ^(safe offline demo mode^).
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
echo   Threads Content Core v5.1 - Starting Demo System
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

echo [2/3] Starting Next.js Frontend ^(http://localhost:3000^)...
pushd "%ROOT%\\frontend"
set "PORT=3000"
set "HOSTNAME=127.0.0.1"
start "Threads-Frontend-3000" cmd /k "node server.js"
popd

echo [3/3] Waiting for services to become ready...
powershell -NoProfile -Command "$ok=$false; for($i=0;$i -lt 20;$i++){ try { $r=Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8001/health -TimeoutSec 2; if($r.StatusCode -eq 200){ $ok=$true; break } } catch {}; Start-Sleep -Milliseconds 700 }; if($ok){ Write-Host '[OK] Backend healthy!' } else { Write-Host '[WARN] Backend still starting; check the Threads-Backend-8001 window.' }"

start "" "http://localhost:3000"

echo.
echo ============================================================
echo   Demo Console : http://localhost:3000
echo   Backend API  : http://127.0.0.1:8001/docs
echo   Stop System  : Run 3_stop_demo.bat
echo ============================================================
pause
"""


STOP_BAT = """@echo off
chcp 65001 >nul
echo ============================================================
echo   Threads Content Core v5.1 - Stopping Demo System
echo ============================================================
powershell -NoProfile -Command "foreach($p in @(8001, 3000)){ $conns = Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue; foreach($c in $conns){ Write-Host ('Stopping PID ' + $c.OwningProcess + ' on port ' + $p); Stop-Process -Id $c.OwningProcess -Force -ErrorAction SilentlyContinue } }"
echo [OK] Services on ports 8001 and 3000 have been stopped.
pause
"""


README_MD = """# Threads 内容内核系统 v5.1 — Windows 10 演示部署指南

本发布包为 **Windows 10 一键演示包**，内置预构建的 Next.js 独立前端（无需在演示机执行 `npm install` 或 `npm run build`）与已预置完整演示数据的 SQLite 数据库（106 条案例、311 条拆解元素、8 套人设、21 条自然植入语料、示例候选稿与看板数据）。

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
2. **首次安装后端依赖**：双击运行 `1_install_backend.bat`（自动创建 `.venv` 并安装 FastAPI / SQLAlchemy / Pillow / Cryptography 等依赖，已默认配置清华 PyPI 镜像，约 1~2 分钟）。
3. **启动系统**：双击运行 `2_start_demo.bat`，会自动拉起后端（`8001`）和前端（`3000`），并在就绪后自动打开浏览器访问 **`http://localhost:3000`**。
4. **停止系统**：演示结束后双击运行 `3_stop_demo.bat`。

---

## 3. 演示模式与真模型切换

默认配置（`backend/.env`）处于**离线安全演示模式**：
- `LLM_PROVIDER=mock`：使用内置确定性规则引擎生成与润色，零 API 费用、断网也可演示全链路。
- `THREADS_PUBLISH_DRY_RUN=true`：发布演练模式，不会向真实 Threads 账号发帖。

### 如需在演示现场接入真实 DeepSeek 大模型：
用记事本打开 `backend\\.env`，修改以下两行后重启 `2_start_demo.bat`：
```env
LLM_PROVIDER=openai
LLM_API_KEY=你的_DeepSeek_API_Key
```

---

## 4. 推荐演示动线（9 个核心页面）

| 页面路径 | 演示看点 |
| :--- | :--- |
| `/overview` | 总览看板：待审核数、待发布数、本周 PR 配比、7 日浏览/互动/粉丝趋势 |
| `/cases` | 案例库（106 条）：100 条活跃库容监控条、人工确认状态、元素拆解、待淘汰筛选与一键归档/恢复 |
| `/studio` | 内容工坊：选人设 + 题材生成候选稿，支持 2~3 版多变体生成与确定性聊天截图渲染 |
| `/` | 三栏式人工审核台：左栏（参考案例 + 人设/记忆摘要）、中栏（成稿 + 渲染图 + 3 项 Checklist：符合人设 / 记忆不打架 / 无 AI 味 + 11 项自检）、右栏（通过/编辑/按原因打回） |
| `/publish` | 排期发布台：日历视图、推荐发布时段、Dry-Run 模拟发布与幂等防重 |
| `/analytics` | 数据复盘：粉丝增长、帖均倍数、元素级表现排行 |
| `/accounts` | 账号与人设库（8 套人设 + 风格/红线配置） |
| `/brands` | 品牌包（Duet US）与市场包版本管理 |
| `/test-api` | Threads 官方 Graph API 配置与连通性自检 |

---

## 5. 常见问题

- **端口被占用**：若本机 3000 或 8001 端口被占用，先运行 `3_stop_demo.bat` 或关闭占用程序后重试。
- **重置演示数据**：重新从压缩包覆盖 `backend\\threads_core.db` 即可恢复初始演示状态。
- **架构文档**：完整系统设计见包内 `doc\\软件架构说明书-v5.1.md`。
"""


def _write_crlf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = text.replace("\r\n", "\n").replace("\n", "\r\n")
    path.write_bytes(normalized.encode("utf-8"))


def _sanitize_sqlite_copy(db_path: Path) -> None:
    conn = sqlite3.connect(str(db_path))
    try:
        cur = conn.cursor()
        tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "accounts" in tables:
            cols = {r[1] for r in cur.execute("PRAGMA table_info(accounts)")}
            if "oauth_access_token" in cols:
                cur.execute("UPDATE accounts SET oauth_access_token = ''")
        if "meta_app_configs" in tables:
            cols = {r[1] for r in cur.execute("PRAGMA table_info(meta_app_configs)")}
            if "threads_app_secret" in cols:
                cur.execute("UPDATE meta_app_configs SET threads_app_secret = ''")
        conn.commit()
    finally:
        conn.close()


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

    # Write clean demo .env from .env.example
    shutil.copy2(ROOT / "backend" / ".env.example", backend_dst / ".env")

    # Copy and sanitize SQLite demo database
    db_src = ROOT / "backend" / "threads_core.db"
    db_dst = backend_dst / "threads_core.db"
    shutil.copy2(db_src, db_dst)
    _sanitize_sqlite_copy(db_dst)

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
    arch_doc = ROOT / "doc" / "软件架构说明书-v5.1.md"
    if arch_doc.exists():
        shutil.copy2(arch_doc, doc_dst / arch_doc.name)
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
