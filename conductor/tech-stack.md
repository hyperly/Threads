# Technology Stack: Threads Content Core System

## Architecture Pattern
- **Modular Monolith with Role-Based Workers**: Single Python backend codebase deployed across distinct runtime roles (`api`, `worker-generation`, `worker-publish`, `worker-data`, `scheduler`) paired with a decoupled Next.js web console.

## Backend (`backend/`)
- **Language & Runtime**: Python 3.12 (`>=3.11` required in `pyproject.toml`)
- **Web Framework & ASGI**: FastAPI (`>=0.115.0`), Uvicorn (`>=0.32.0`)
- **ORM & Migrations**: SQLAlchemy 2.0 (`>=2.0.36`) with ORM multi-tenant hooks, Alembic (`>=1.14.0`)
- **Validation & Settings**: Pydantic (`>=2.10.0`), pydantic-settings (`>=2.6.0`)
- **HTTP Client & Integrations**: HTTPX (`>=0.28.0`) for Threads Graph/OAuth APIs, LLM providers, Stripe REST, and mailer integrations
- **CLI, Imaging & Security**: Typer (`>=0.15.0`), Pillow (`>=10.0.0`) for chat-log/profile-card rendering, Cryptography (`>=44.0.0`) for secrets/token encryption
- **Packaging & Testing**: Hatchling build backend, `uv` / `pip`, `pytest` (`>=8.3.0`) + `pytest-asyncio` (`>=0.24.0`)

## Frontend (`frontend/`)
- **Runtime & Language**: Node.js 20, TypeScript (`^5.7.2`)
- **Framework**: Next.js 15 (`^15.1.0`, App Router), React 19 (`^19.0.0`)
- **Styling & UI Primitives**: Tailwind CSS (`^3.4.17`), Radix UI (`alert-dialog`, `dialog`, `dropdown-menu`, `slot`, `tooltip`), `lucide-react`, `sonner`, `class-variance-authority`, `clsx`, `tailwind-merge`
- **State, Data & Forms**: TanStack Query (`^5.108.6`), TanStack Table (`^9.3.1`), TanStack Virtual (`^3.14.32`), `openapi-fetch` (`^0.17.0`) + `openapi-typescript` (`^7.13.0`), React Hook Form (`^7.93.0`) + Zod (`^4.6.7`)
- **Visualization, DnD & i18n**: Recharts (`^3.11.3`), `@dnd-kit/*`, `next-intl` (`^4.16.4`)
- **Testing & UI Docs**: Playwright (`^1.65.2`), Storybook 11 (`^11.0.3` with `@storybook/addon-a11y` & `@storybook/addon-docs`)

## Data, Storage & Infrastructure
- **Primary Database**: PostgreSQL 16 (`psycopg[binary]>=3.2.0`) with Row-Level Security (RLS) in production; SQLite supported for local development and CI migration checks
- **Cache & Coordination**: Redis 7 (distributed locking/scheduler coordination)
- **Asset Storage**: S3 / Cloudflare R2 object storage (with local `/app/rendered_assets` fallback)
- **Containerization & CI**: Docker & Docker Compose (`docker-compose.yml`, `docker-compose.prod.yml`), GitHub Actions (`.github/workflows/ci.yml`)
