# Product Definition: Threads Content Core System

## Overview
**Threads Content Core System** (`threads-content-core`) is a multi-tenant SaaS platform built for brand owners and content operations agencies to manage end-to-end Threads content marketing. It combines brand-replaceable configuration packages, persona consistency management, an admitted viral reference case library, multi-provider LLM content generation, automated quality gates, a human review console, timezone-aware scheduling, official Threads API publishing, comment engagement, and element-level performance feedback.

## Target Users & Roles
- **Organization Owner / Workspace Admin (`owner`, `admin`)**: Manages organization governance (dry-run safeguards, four-eyes review), multi-workspace isolation, Threads OAuth 2.0 account binding, brand/market packs, reference case admission/imports, LLM gateway/BYOK budgets, team memberships, billing, and audit logs.
- **Content Operator (`operator`)**: Executes daily content operations within assigned workspaces—maintaining personas and post memories, generating candidate drafts or daily autopilot plans, reviewing and editing posts in the three-column review console, scheduling publications, and handling comment replies/deletions in the inbox.
- **Platform Ops**: Oversees global emergency publish stops, feature flags, tenant status, async job retries, and observability metrics via dedicated operational auth.

## Core Capabilities
1. **Multi-Tenant Organization & Workspace Isolation**: Three-tier model (`Organization -> Workspace -> Business Entities`) enforced across request auth, SQLAlchemy ORM filtering/flush guards, and PostgreSQL Row-Level Security (RLS).
2. **Configurable Brand Packs, Market Packs & Personas**: Versioned brand compliance rules, insertion guidelines, market language/compliance settings, and per-account personas with post memory and life-bible fact tracking to prevent cross-post contradictions.
3. **Reference Case Library & Element Extraction**: Admitted viral Threads posts decomposed into reusable structural elements (hooks, story arcs, language rhythms, visual evidence) with explicit usage scope and brand insertion permissions.
4. **Content Production & Daily Autopilot**: Asynchronous multi-variant generation with SSE progress streaming, visual asset rendering (chat logs, profile cards), and daily-life autopilot scheduling with hot-topic integration.
5. **Quality Gate & Three-Column Human Review**: Automated checks (AI-smell detection, forbidden-word rules, brand insertion constraints, memory consistency) paired with side-by-side human review, inline editing, and targeted regeneration.
6. **Scheduling, Official Threads API Publishing & Engagement**: Per-account local timezone calendars, PR-to-organic ratio monitoring, atomic worker claiming with exponential backoff, OAuth token lifecycle management, comment sync/reply drafting, and D1/D3/D7 performance feedback mapped back to case elements.
7. **Commercial Infrastructure**: Multi-provider LLM gateway (with BYOK and prompt versioning), Stripe checkout/portal/webhook billing, and immutable before/after audit logging.

## Guiding Product Principles
1. **Brand-Replaceable Architecture**: All brand-specific assets, rules, and examples live in swappable Brand Packs—no brand logic is hardcoded.
2. **Human-in-the-Loop Gatekeeping**: Content and comment replies pass through explicit human approval or controlled review gates before external publication.
3. **Authentic Native Voice**: Prioritize organic daily content over promotional posts, keeping PR mentions natural and strictly within inventory/story fit.
4. **Zero Fabrication**: Distinguish unverified concept drafts from material-backed posts; never invent product capabilities or fake user testimonials.
5. **Official API Compliance**: Publish and collect insights strictly via official Threads APIs and approved OAuth flows.
