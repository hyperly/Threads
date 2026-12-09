"""Multi-tenant & workspace isolation primitives (ORM scoping + PostgreSQL RLS)."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import String, and_, event, or_, text
from sqlalchemy.orm import Mapped, Session, mapped_column, with_loader_criteria

DEFAULT_TENANT_ID = "org_default"
DEFAULT_WORKSPACE_ID = "ws_default"

# Session.info keys
_INFO_TENANT_ID = "tenant_id"
_INFO_WORKSPACE_ID = "workspace_id"


class TenantScoped:
    """Mixin for strictly private tenant+workspace business tables."""

    tenant_id: Mapped[str] = mapped_column(
        String(64), nullable=False, default=DEFAULT_TENANT_ID, index=True
    )
    workspace_id: Mapped[str] = mapped_column(
        String(64), nullable=False, default=DEFAULT_WORKSPACE_ID, index=True
    )


class SharedOrTenantScoped:
    """Mixin for tables supporting platform-public rows (NULL tenant_id) + tenant-private rows."""

    tenant_id: Mapped[str | None] = mapped_column(
        String(64), nullable=True, default=None, index=True
    )
    workspace_id: Mapped[str | None] = mapped_column(
        String(64), nullable=True, default=None, index=True
    )


# Explicit table registries for PostgreSQL RLS DDL generation & verification
TENANT_PRIVATE_TABLES: tuple[str, ...] = (
    "accounts",
    "personas",
    "brands",
    "brand_versions",
    "candidates",
    "publish_tasks",
    "element_feedbacks",
    "post_memories",
    "post_comments",
    "daily_follower_snapshots",
    "case_admission_audits",
    "case_usage_logs",
    "api_selftest_logs",
    "audit_logs",
    "jobs",
    "generation_plans",
    "outbox_events",
    "usage_records",
    "support_access_grants",
    "workspace_subscriptions",
    "market_overrides",
    "memberships",
    "invitations",
    "user_sessions",
    "api_keys",
    "oauth_states",
    "persona_facts",
)

TENANT_SHARED_OR_PRIVATE_TABLES: tuple[str, ...] = (
    "reference_cases",
    "case_elements",
    "insertion_language_samples",
    "prompt_templates",
    "hot_topics",
)

TENANT_ONLY_TABLES: tuple[str, ...] = (
    "workspaces",
    "tenant_meta_apps",
    "tenant_llm_configs",
)


def get_session_tenant(db: Session) -> tuple[str | None, str | None]:
    """Return currently bound (tenant_id, workspace_id) on a SQLAlchemy Session."""
    return db.info.get(_INFO_TENANT_ID), db.info.get(_INFO_WORKSPACE_ID)


def bind_session_tenant(db: Session, *, tenant_id: str, workspace_id: str) -> None:
    """Bind tenant_id + workspace_id onto a SQLAlchemy Session and propagate PG RLS settings."""
    prev_tid = db.info.get(_INFO_TENANT_ID)
    prev_wid = db.info.get(_INFO_WORKSPACE_ID)
    switched = (prev_tid is not None and prev_tid != tenant_id) or (
        prev_wid is not None and prev_wid != workspace_id
    )
    db.info[_INFO_TENANT_ID] = tenant_id
    db.info[_INFO_WORKSPACE_ID] = workspace_id

    # If reusing a session across contexts (e.g. in tests or workers), clear identity map so
    # db.get() cannot return a stale cross-tenant object cached in memory.
    if switched and not db.new and not db.dirty and not db.deleted:
        db.expunge_all()

    # If a PostgreSQL transaction is already open, apply local GUC immediately.
    if db.in_transaction() and db.bind is not None and db.bind.dialect.name == "postgresql":
        db.execute(
            text(
                "SELECT set_config('app.tenant_id', :tid, true), "
                "set_config('app.workspace_id', :wid, true)"
            ),
            {"tid": tenant_id, "wid": workspace_id},
        )


def clear_session_tenant(db: Session) -> None:
    """Clear bound tenant/workspace context from a Session."""
    db.info.pop(_INFO_TENANT_ID, None)
    db.info.pop(_INFO_WORKSPACE_ID, None)


@contextmanager
def tenant_context(db: Session, *, tenant_id: str, workspace_id: str) -> Iterator[Session]:
    """Temporarily bind a tenant+workspace context on a Session (for workers/tests)."""
    prev_tid, prev_wid = get_session_tenant(db)
    bind_session_tenant(db, tenant_id=tenant_id, workspace_id=workspace_id)
    try:
        yield db
    finally:
        if prev_tid is not None and prev_wid is not None:
            bind_session_tenant(db, tenant_id=prev_tid, workspace_id=prev_wid)
        else:
            clear_session_tenant(db)


def generate_pg_rls_upgrade_sql() -> list[str]:
    """Generate PostgreSQL RLS enable + force + dual-key (tenant_id & workspace_id) policy DDL."""
    stmts: list[str] = []
    for table in TENANT_PRIVATE_TABLES:
        stmts.append(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
        stmts.append(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
        stmts.append(f'DROP POLICY IF EXISTS tenant_workspace_isolation ON "{table}"')
        stmts.append(
            f'CREATE POLICY tenant_workspace_isolation ON "{table}" '
            "USING ("
            "tenant_id = current_setting('app.tenant_id', true) "
            "AND workspace_id = current_setting('app.workspace_id', true)"
            ") "
            "WITH CHECK ("
            "tenant_id = current_setting('app.tenant_id', true) "
            "AND workspace_id = current_setting('app.workspace_id', true)"
            ")"
        )
    for table in TENANT_SHARED_OR_PRIVATE_TABLES:
        stmts.append(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
        stmts.append(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
        stmts.append(f'DROP POLICY IF EXISTS tenant_workspace_isolation ON "{table}"')
        stmts.append(
            f'CREATE POLICY tenant_workspace_isolation ON "{table}" '
            "USING ("
            "tenant_id IS NULL OR ("
            "tenant_id = current_setting('app.tenant_id', true) "
            "AND workspace_id = current_setting('app.workspace_id', true)"
            ")"
            ") "
            "WITH CHECK ("
            "tenant_id = current_setting('app.tenant_id', true) "
            "AND workspace_id = current_setting('app.workspace_id', true)"
            ")"
        )
    for table in TENANT_ONLY_TABLES:
        stmts.append(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
        stmts.append(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
        stmts.append(f'DROP POLICY IF EXISTS tenant_workspace_isolation ON "{table}"')
        stmts.append(
            f'CREATE POLICY tenant_workspace_isolation ON "{table}" '
            "USING (tenant_id = current_setting('app.tenant_id', true)) "
            "WITH CHECK (tenant_id = current_setting('app.tenant_id', true))"
        )
    return stmts


def generate_pg_rls_downgrade_sql() -> list[str]:
    """Generate PostgreSQL DDL to drop RLS policies and disable RLS cleanly."""
    stmts: list[str] = []
    for table in TENANT_PRIVATE_TABLES + TENANT_SHARED_OR_PRIVATE_TABLES + TENANT_ONLY_TABLES:
        stmts.append(f'DROP POLICY IF EXISTS tenant_workspace_isolation ON "{table}"')
        stmts.append(f'ALTER TABLE "{table}" NO FORCE ROW LEVEL SECURITY')
        stmts.append(f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY')
    return stmts


def _install_session_hooks() -> None:
    """Register global SQLAlchemy Session hooks for ORM scoping, write guards, and PG RLS."""

    @event.listens_for(Session, "after_begin")
    def _set_pg_rls_context(session: Session, transaction, connection) -> None:
        if connection.dialect.name != "postgresql":
            return
        tid = session.info.get(_INFO_TENANT_ID)
        wid = session.info.get(_INFO_WORKSPACE_ID)
        if tid and wid:
            connection.execute(
                text(
                    "SELECT set_config('app.tenant_id', :tid, true), "
                    "set_config('app.workspace_id', :wid, true)"
                ),
                {"tid": str(tid), "wid": str(wid)},
            )

    @event.listens_for(Session, "do_orm_execute")
    def _apply_tenant_workspace_filter(execute_state) -> None:
        if not execute_state.is_select:
            return
        if execute_state.execution_options.get("skip_tenant_filter", False):
            return
        tid = execute_state.session.info.get(_INFO_TENANT_ID)
        wid = execute_state.session.info.get(_INFO_WORKSPACE_ID)
        if not tid or not wid:
            return
        execute_state.statement = execute_state.statement.options(
            with_loader_criteria(
                TenantScoped,
                lambda cls: and_(cls.tenant_id == tid, cls.workspace_id == wid),
                include_aliases=True,
            ),
            with_loader_criteria(
                SharedOrTenantScoped,
                lambda cls: or_(
                    cls.tenant_id.is_(None),
                    and_(cls.tenant_id == tid, cls.workspace_id == wid),
                ),
                include_aliases=True,
            ),
        )

    @event.listens_for(Session, "before_flush")
    def _stamp_and_guard_tenant_writes(session: Session, flush_context, instances) -> None:
        tid = session.info.get(_INFO_TENANT_ID)
        wid = session.info.get(_INFO_WORKSPACE_ID)
        if not tid or not wid:
            return
        if session.info.get("skip_tenant_write_guard", False):
            return

        for obj in session.new:
            if isinstance(obj, TenantScoped):
                if not obj.tenant_id or obj.tenant_id == DEFAULT_TENANT_ID:
                    obj.tenant_id = tid
                elif obj.tenant_id != tid:
                    raise PermissionError(
                        f"Cross-tenant write blocked: attempted tenant '{obj.tenant_id}' inside '{tid}'"
                    )
                if not obj.workspace_id or obj.workspace_id == DEFAULT_WORKSPACE_ID:
                    obj.workspace_id = wid
                elif obj.workspace_id != wid:
                    raise PermissionError(
                        f"Cross-workspace write blocked: attempted workspace '{obj.workspace_id}' inside '{wid}'"
                    )

        for obj in list(session.dirty) + list(session.deleted):
            if obj.__class__.__name__ == "AuditLog":
                raise PermissionError("AuditLog is append-only and cannot be updated or deleted")
            if isinstance(obj, TenantScoped):
                if obj.tenant_id != tid or obj.workspace_id != wid:
                    raise PermissionError(
                        f"Cross-tenant mutation blocked on {type(obj).__name__} "
                        f"({obj.tenant_id}/{obj.workspace_id} != {tid}/{wid})"
                    )


_install_session_hooks()
