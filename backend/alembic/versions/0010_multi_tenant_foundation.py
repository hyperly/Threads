"""Multi-tenant foundation: organizations, workspaces, memberships, sessions, api_keys, oauth_states,
market_overrides, tenant_meta_apps, TenantScoped columns, workspace-safe unique constraints, and PG RLS.

Revision ID: 0010_multi_tenant_foundation
Revises: 0009_workspace_billing
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from app.core.tenancy import (
    DEFAULT_TENANT_ID,
    DEFAULT_WORKSPACE_ID,
    generate_pg_rls_downgrade_sql,
    generate_pg_rls_upgrade_sql,
)

revision: str = "0010_multi_tenant_foundation"
down_revision: str | None = "0009_workspace_billing"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json_type() -> sa.JSON:
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


PRIVATE_EXISTING_TABLES: tuple[str, ...] = (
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
    "workspace_subscriptions",
)

SHARED_EXISTING_TABLES: tuple[str, ...] = (
    "reference_cases",
    "case_elements",
    "insertion_language_samples",
)


def _drop_single_col_unique_if_present(table_name: str, column_name: str) -> None:
    """Safely drop an existing single-column unique constraint or unique index on PG or SQLite."""
    bind = op.get_bind()
    insp = sa.inspect(bind)
    dialect = bind.dialect.name

    for uc in insp.get_unique_constraints(table_name):
        if list(uc.get("column_names") or []) == [column_name]:
            name = uc.get("name")
            if name:
                if dialect == "sqlite":
                    with op.batch_alter_table(table_name, recreate="always") as batch_op:
                        batch_op.drop_constraint(name, type_="unique")
                else:
                    op.drop_constraint(name, table_name, type_="unique")
            elif dialect == "sqlite":
                # SQLite anonymous UNIQUE constraint: rebuild table via batch_alter_table with naming_convention
                naming = {"uq": "uq_%(table_name)s_%(column_0_name)s"}
                with op.batch_alter_table(table_name, recreate="always", naming_convention=naming) as batch_op:
                    batch_op.drop_constraint(f"uq_{table_name}_{column_name}", type_="unique")
            return

    for idx in insp.get_indexes(table_name):
        if idx.get("unique") and list(idx.get("column_names") or []) == [column_name]:
            idx_name = idx.get("name")
            if idx_name and not idx_name.startswith("sqlite_autoindex_"):
                op.drop_index(idx_name, table_name=table_name)


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name
    json_t = _json_type()
    now_iso = datetime.now(timezone.utc)

    # 1. Create core multi-tenant tables
    op.create_table(
        "organizations",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("slug", sa.String(64), nullable=False, unique=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="ACTIVE"),
        sa.Column("dry_run_mode", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_organizations_slug", "organizations", ["slug"])

    op.create_table(
        "workspaces",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.String(64),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("slug", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="ACTIVE"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "slug", name="uq_workspaces_tenant_slug"),
    )
    op.create_index("ix_workspaces_tenant_id", "workspaces", ["tenant_id"])

    op.create_table(
        "memberships",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("workspace_id", sa.String(64), nullable=False),
        sa.Column("user_id", sa.String(64), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(32), nullable=False, server_default="editor"),
        sa.Column("status", sa.String(32), nullable=False, server_default="ACTIVE"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "workspace_id", name="uq_memberships_user_workspace"),
    )
    op.create_index("ix_memberships_tenant_id", "memberships", ["tenant_id"])
    op.create_index("ix_memberships_workspace_id", "memberships", ["workspace_id"])
    op.create_index("ix_memberships_user_id", "memberships", ["user_id"])
    op.create_index("idx_memberships_tenant_workspace", "memberships", ["tenant_id", "workspace_id"])

    op.create_table(
        "invitations",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("workspace_id", sa.String(64), nullable=False),
        sa.Column("email", sa.String(160), nullable=False),
        sa.Column("role", sa.String(32), nullable=False, server_default="editor"),
        sa.Column("token_hash", sa.String(128), nullable=False, unique=True),
        sa.Column("invited_by_user_id", sa.String(64), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_invitations_tenant_id", "invitations", ["tenant_id"])
    op.create_index("ix_invitations_workspace_id", "invitations", ["workspace_id"])
    op.create_index("ix_invitations_email", "invitations", ["email"])

    op.create_table(
        "user_sessions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("workspace_id", sa.String(64), nullable=False),
        sa.Column("user_id", sa.String(64), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(128), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ip_address", sa.String(64), nullable=True),
        sa.Column("user_agent", sa.String(256), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_user_sessions_tenant_id", "user_sessions", ["tenant_id"])
    op.create_index("ix_user_sessions_workspace_id", "user_sessions", ["workspace_id"])
    op.create_index("ix_user_sessions_user_id", "user_sessions", ["user_id"])

    op.create_table(
        "api_keys",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("workspace_id", sa.String(64), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("key_prefix", sa.String(24), nullable=False),
        sa.Column("key_hash", sa.String(128), nullable=False, unique=True),
        sa.Column("role", sa.String(32), nullable=False, server_default="editor"),
        sa.Column("scopes", json_t, nullable=False),
        sa.Column("created_by_user_id", sa.String(64), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_api_keys_tenant_id", "api_keys", ["tenant_id"])
    op.create_index("ix_api_keys_workspace_id", "api_keys", ["workspace_id"])

    op.create_table(
        "oauth_states",
        sa.Column("state", sa.String(128), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("workspace_id", sa.String(64), nullable=False),
        sa.Column("initiated_by", sa.String(64), nullable=False, server_default="admin"),
        sa.Column("payload", json_t, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_oauth_states_tenant_id", "oauth_states", ["tenant_id"])
    op.create_index("ix_oauth_states_workspace_id", "oauth_states", ["workspace_id"])

    op.create_table(
        "market_overrides",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("workspace_id", sa.String(64), nullable=False),
        sa.Column(
            "market_id",
            sa.String(32),
            sa.ForeignKey("market_packs.market_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("compliance_notes", sa.Text(), nullable=True),
        sa.Column("ai_high_freq_words", json_t, nullable=True),
        sa.Column("ai_template_phrases", json_t, nullable=True),
        sa.Column("skepticism_keywords", json_t, nullable=True),
        sa.Column("safety_exclusions", json_t, nullable=True),
        sa.Column("case_search_directions", json_t, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("workspace_id", "market_id", name="uq_market_overrides_workspace_market"),
    )
    op.create_index("ix_market_overrides_tenant_id", "market_overrides", ["tenant_id"])
    op.create_index("ix_market_overrides_workspace_id", "market_overrides", ["workspace_id"])
    op.create_index("ix_market_overrides_market_id", "market_overrides", ["market_id"])

    op.create_table(
        "tenant_meta_apps",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.String(64),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("app_name", sa.String(128), nullable=False, server_default="Custom Threads App"),
        sa.Column("threads_app_id", sa.String(128), nullable=False, server_default=""),
        sa.Column("threads_app_secret", sa.Text(), nullable=False, server_default=""),
        sa.Column("redirect_uri", sa.Text(), nullable=False, server_default=""),
        sa.Column("required_scopes", json_t, nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_tenant_meta_apps_tenant_id", "tenant_meta_apps", ["tenant_id"])

    # 2. Seed default Organization & Workspace for existing data backfill
    orgs_tbl = sa.table(
        "organizations",
        sa.column("id", sa.String),
        sa.column("name", sa.String),
        sa.column("slug", sa.String),
        sa.column("status", sa.String),
        sa.column("dry_run_mode", sa.Boolean),
        sa.column("created_at", sa.DateTime),
        sa.column("updated_at", sa.DateTime),
    )
    ws_tbl = sa.table(
        "workspaces",
        sa.column("id", sa.String),
        sa.column("tenant_id", sa.String),
        sa.column("name", sa.String),
        sa.column("slug", sa.String),
        sa.column("status", sa.String),
        sa.column("created_at", sa.DateTime),
        sa.column("updated_at", sa.DateTime),
    )
    op.bulk_insert(
        orgs_tbl,
        [
            {
                "id": DEFAULT_TENANT_ID,
                "name": "Default Organization",
                "slug": "default",
                "status": "ACTIVE",
                "dry_run_mode": True,
                "created_at": now_iso,
                "updated_at": now_iso,
            }
        ],
    )
    op.bulk_insert(
        ws_tbl,
        [
            {
                "id": DEFAULT_WORKSPACE_ID,
                "tenant_id": DEFAULT_TENANT_ID,
                "name": "Default Workspace",
                "slug": "default",
                "status": "ACTIVE",
                "created_at": now_iso,
                "updated_at": now_iso,
            }
        ],
    )

    # 3. Add tenant_id & workspace_id (nullable -> backfill -> NOT NULL + indexes) on private tables
    for table in PRIVATE_EXISTING_TABLES:
        op.add_column(
            table,
            sa.Column("tenant_id", sa.String(64), nullable=True, server_default=DEFAULT_TENANT_ID),
        )
        op.add_column(
            table,
            sa.Column("workspace_id", sa.String(64), nullable=True, server_default=DEFAULT_WORKSPACE_ID),
        )
        bind.execute(
            sa.text(
                f'UPDATE "{table}" SET tenant_id = :tid, workspace_id = :wid '
                "WHERE tenant_id IS NULL OR workspace_id IS NULL"
            ),
            {"tid": DEFAULT_TENANT_ID, "wid": DEFAULT_WORKSPACE_ID},
        )
        with op.batch_alter_table(table) as batch_op:
            batch_op.alter_column("tenant_id", existing_type=sa.String(64), nullable=False)
            batch_op.alter_column("workspace_id", existing_type=sa.String(64), nullable=False)
        op.create_index(f"ix_{table}_tenant_id", table, ["tenant_id"])
        op.create_index(f"ix_{table}_workspace_id", table, ["workspace_id"])

    # 4. Add nullable tenant_id & workspace_id on platform-public/tenant-private shared tables
    for table in SHARED_EXISTING_TABLES:
        op.add_column(table, sa.Column("tenant_id", sa.String(64), nullable=True))
        op.add_column(table, sa.Column("workspace_id", sa.String(64), nullable=True))
        op.create_index(f"ix_{table}_tenant_id", table, ["tenant_id"])
        op.create_index(f"ix_{table}_workspace_id", table, ["workspace_id"])

    # 5. Add new schema fields & backfill slugs/codes
    op.add_column("accounts", sa.Column("threads_user_id", sa.String(128), nullable=True))
    op.create_index("ix_accounts_threads_user_id", "accounts", ["threads_user_id"])

    op.add_column("brands", sa.Column("slug", sa.String(64), nullable=False, server_default=""))
    bind.execute(sa.text("UPDATE brands SET slug = brand_id WHERE slug = '' OR slug IS NULL"))
    op.create_index("ix_brands_slug", "brands", ["slug"])

    op.add_column("reference_cases", sa.Column("code", sa.String(64), nullable=False, server_default=""))
    bind.execute(sa.text("UPDATE reference_cases SET code = case_id WHERE code = '' OR code IS NULL"))
    op.create_index("ix_reference_cases_code", "reference_cases", ["code"])

    op.add_column("publish_tasks", sa.Column("locked_by", sa.String(128), nullable=True))
    op.add_column("publish_tasks", sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True))

    op.add_column("post_comments", sa.Column("retain_until", sa.DateTime(timezone=True), nullable=True))

    # 6. Replace global unique constraints with tenant/workspace-scoped constraints
    _drop_single_col_unique_if_present("accounts", "handle")
    with op.batch_alter_table("accounts") as batch_op:
        batch_op.create_unique_constraint("uq_accounts_tenant_handle", ["tenant_id", "handle"])

    op.create_index(
        "uq_accounts_active_threads_user_id",
        "accounts",
        ["threads_user_id"],
        unique=True,
        sqlite_where=sa.text("threads_user_id IS NOT NULL AND status != 'DISCONNECTED'"),
        postgresql_where=sa.text("threads_user_id IS NOT NULL AND status != 'DISCONNECTED'"),
    )

    _drop_single_col_unique_if_present("personas", "persona_key")
    with op.batch_alter_table("personas") as batch_op:
        batch_op.create_unique_constraint("uq_personas_workspace_key", ["workspace_id", "persona_key"])

    with op.batch_alter_table("brands") as batch_op:
        batch_op.create_unique_constraint("uq_brands_workspace_slug", ["workspace_id", "slug"])

    with op.batch_alter_table("reference_cases") as batch_op:
        batch_op.create_unique_constraint("uq_ref_cases_workspace_code", ["workspace_id", "code"])

    _drop_single_col_unique_if_present("publish_tasks", "idempotency_key")
    with op.batch_alter_table("publish_tasks") as batch_op:
        batch_op.create_unique_constraint("uq_publish_tasks_tenant_idem", ["tenant_id", "idempotency_key"])

    _drop_single_col_unique_if_present("post_comments", "threads_comment_id")
    with op.batch_alter_table("post_comments") as batch_op:
        batch_op.create_unique_constraint("uq_post_comments_account_comment", ["account_id", "threads_comment_id"])

    with op.batch_alter_table("workspace_subscriptions") as batch_op:
        batch_op.create_unique_constraint("uq_workspace_subscriptions_workspace", ["workspace_id"])

    # 7. Backfill existing users into default workspace memberships
    existing_users = bind.execute(sa.text("SELECT id, role FROM users")).fetchall()
    if existing_users:
        mem_tbl = sa.table(
            "memberships",
            sa.column("id", sa.String),
            sa.column("tenant_id", sa.String),
            sa.column("workspace_id", sa.String),
            sa.column("user_id", sa.String),
            sa.column("role", sa.String),
            sa.column("status", sa.String),
            sa.column("created_at", sa.DateTime),
            sa.column("updated_at", sa.DateTime),
        )
        rows = []
        first_admin_promoted = False
        for uid, urole in existing_users:
            mapped_role = "editor"
            if urole == "admin":
                mapped_role = "owner" if not first_admin_promoted else "admin"
                first_admin_promoted = True
            elif urole == "reviewer":
                mapped_role = "reviewer"
            rows.append(
                {
                    "id": f"mem_{uid}",
                    "tenant_id": DEFAULT_TENANT_ID,
                    "workspace_id": DEFAULT_WORKSPACE_ID,
                    "user_id": uid,
                    "role": mapped_role,
                    "status": "ACTIVE",
                    "created_at": now_iso,
                    "updated_at": now_iso,
                }
            )
        op.bulk_insert(mem_tbl, rows)

    # 8. Enable PostgreSQL Row-Level Security (dual-key: tenant_id + workspace_id)
    if dialect == "postgresql":
        for stmt in generate_pg_rls_upgrade_sql():
            bind.execute(sa.text(stmt))


def downgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    # 1. Disable PostgreSQL RLS first
    if dialect == "postgresql":
        for stmt in generate_pg_rls_downgrade_sql():
            bind.execute(sa.text(stmt))

    # 2. Restore original single-column unique constraints & drop new composite constraints
    with op.batch_alter_table("workspace_subscriptions") as batch_op:
        batch_op.drop_constraint("uq_workspace_subscriptions_workspace", type_="unique")

    with op.batch_alter_table("post_comments") as batch_op:
        batch_op.drop_constraint("uq_post_comments_account_comment", type_="unique")
        batch_op.create_unique_constraint("uq_post_comments_threads_comment_id", ["threads_comment_id"])

    with op.batch_alter_table("publish_tasks") as batch_op:
        batch_op.drop_constraint("uq_publish_tasks_tenant_idem", type_="unique")
        batch_op.create_unique_constraint("uq_publish_tasks_idempotency_key", ["idempotency_key"])

    with op.batch_alter_table("reference_cases") as batch_op:
        batch_op.drop_constraint("uq_ref_cases_workspace_code", type_="unique")

    with op.batch_alter_table("brands") as batch_op:
        batch_op.drop_constraint("uq_brands_workspace_slug", type_="unique")

    with op.batch_alter_table("personas") as batch_op:
        batch_op.drop_constraint("uq_personas_workspace_key", type_="unique")
        batch_op.create_unique_constraint("uq_personas_persona_key", ["persona_key"])

    op.drop_index("uq_accounts_active_threads_user_id", table_name="accounts")
    with op.batch_alter_table("accounts") as batch_op:
        batch_op.drop_constraint("uq_accounts_tenant_handle", type_="unique")
        batch_op.create_unique_constraint("uq_accounts_handle", ["handle"])

    # 3. Drop added columns
    op.drop_column("post_comments", "retain_until")
    op.drop_column("publish_tasks", "locked_at")
    op.drop_column("publish_tasks", "locked_by")
    op.drop_index("ix_reference_cases_code", table_name="reference_cases")
    op.drop_column("reference_cases", "code")
    op.drop_index("ix_brands_slug", table_name="brands")
    op.drop_column("brands", "slug")
    op.drop_index("ix_accounts_threads_user_id", table_name="accounts")
    op.drop_column("accounts", "threads_user_id")

    for table in SHARED_EXISTING_TABLES:
        op.drop_index(f"ix_{table}_workspace_id", table_name=table)
        op.drop_index(f"ix_{table}_tenant_id", table_name=table)
        op.drop_column(table, "workspace_id")
        op.drop_column(table, "tenant_id")

    for table in PRIVATE_EXISTING_TABLES:
        op.drop_index(f"ix_{table}_workspace_id", table_name=table)
        op.drop_index(f"ix_{table}_tenant_id", table_name=table)
        op.drop_column(table, "workspace_id")
        op.drop_column(table, "tenant_id")

    # 4. Drop new multi-tenant tables
    op.drop_table("tenant_meta_apps")
    op.drop_table("market_overrides")
    op.drop_table("oauth_states")
    op.drop_table("api_keys")
    op.drop_table("user_sessions")
    op.drop_table("invitations")
    op.drop_table("memberships")
    op.drop_table("workspaces")
    op.drop_table("organizations")
