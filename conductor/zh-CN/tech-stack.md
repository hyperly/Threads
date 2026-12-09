# 技术栈：Threads 内容运营核心系统

## 架构模式
- **按进程角色部署的模块化单体（Modular Monolith with Role-Based Workers）**：单一 Python 后端代码库按不同运行角色部署（`api`、`worker-generation`、`worker-publish`、`worker-data`、`scheduler`），搭配解耦的 Next.js Web 控制台。

## 后端（`backend/`）
- **语言与运行时**：Python 3.12（`pyproject.toml` 要求 `>=3.11`）
- **Web 框架与 ASGI**：FastAPI（`>=0.115.0`）、Uvicorn（`>=0.32.0`）
- **ORM 与数据库迁移**：SQLAlchemy 2.0（`>=2.0.36`，含 ORM 多租户隔离拦截钩子）、Alembic（`>=1.14.0`）
- **数据校验与配置**：Pydantic（`>=2.10.0`）、pydantic-settings（`>=2.6.0`）
- **HTTP 客户端与外部集成**：HTTPX（`>=0.28.0`），用于对接 Threads Graph/OAuth API、各 LLM 厂商接口、Stripe REST API 及邮件发送服务
- **CLI、图像渲染与安全**：Typer（`>=0.15.0`）、Pillow（`>=10.0.0`，用于聊天截图与资料卡渲染）、Cryptography（`>=44.0.0`，用于密钥与 Token 加密）
- **构建与测试**：Hatchling 构建后端、`uv` / `pip`、`pytest`（`>=8.3.0`）+ `pytest-asyncio`（`>=0.24.0`）

## 前端（`frontend/`）
- **运行时与语言**：Node.js 20、TypeScript（`^5.7.2`）
- **核心框架**：Next.js 15（`^15.1.0`，App Router）、React 19（`^19.0.0`）
- **样式与 UI 基础组件**：Tailwind CSS（`^3.4.17`）、Radix UI（`alert-dialog`、`dialog`、`dropdown-menu`、`slot`、`tooltip`）、`lucide-react`、`sonner`、`class-variance-authority`、`clsx`、`tailwind-merge`
- **状态管理、数据请求与表单**：TanStack Query（`^5.108.6`）、TanStack Table（`^9.3.1`）、TanStack Virtual（`^3.14.32`）、`openapi-fetch`（`^0.17.0`）+ `openapi-typescript`（`^7.13.0`）、React Hook Form（`^7.93.0`）+ Zod（`^4.6.7`）
- **图表可视化、拖拽与国际化**：Recharts（`^3.11.3`）、`@dnd-kit/*`、`next-intl`（`^4.16.4`）
- **测试与组件文档**：Playwright（`^1.65.2`）、Storybook 11（`^11.0.3`，集成 `@storybook/addon-a11y` 与 `@storybook/addon-docs`）

## 数据存储与基础设施
- **主数据库**：PostgreSQL 16（`psycopg[binary]>=3.2.0`，生产环境启用行级安全 RLS）；本地开发与 CI 迁移校验支持 SQLite
- **缓存与分布式协调**：Redis 7（分布式锁与调度器选主协调）
- **素材对象存储**：S3 / Cloudflare R2 对象存储（支持本地 `/app/rendered_assets` 目录回退）
- **容器化与 CI**：Docker & Docker Compose（`docker-compose.yml`、`docker-compose.prod.yml`）、GitHub Actions（`.github/workflows/ci.yml`）
