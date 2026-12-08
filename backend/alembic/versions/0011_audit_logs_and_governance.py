"""Phase 2 governance: append-only audit_logs table (with PG RLS), candidate authorship, and Four-Eyes toggles.

Revision ID: 0011_audit_logs_and_governance
Revises: 0010_multi_tenant_foundation
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0011_audit_logs_and_governance"
down_revision: str | None = "0010_multi_tenant_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json_type() -> sa.JSON:
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    bind = op.get_bind()
    json_t = _json_type()

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("workspace_id", sa.String(64), nullable=False),
        sa.Column("actor_user_id", sa.String(64), nullable=True),
        sa.Column("actor_username", sa.String(128), nullable=False),
        sa.Column("actor_type", sa.String(32), nullable=False, server_default="user"),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("resource_type", sa.String(64), nullable=False),
        sa.Column("resource_id", sa.String(128), nullable=False, server_default=""),
        sa.Column("status", sa.String(16), nullable=False, server_default="success"),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("before_data", json_t, nullable=True),
        sa.Column("after_data", json_t, nullable=True),
        sa.Column("ip_address", sa.String(64), nullable=True),
        sa.Column("user_agent", sa.String(256), nullable=True),
        sa.Column("request_id", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_audit_logs_tenant_id", "audit_logs", ["tenant_id"])
    op.create_index("ix_audit_logs_workspace_id", "audit_logs", ["workspace_id"])
    op.create_index("ix_audit_logs_actor_user_id", "audit_logs", ["actor_user_id"])
    op.create_index("ix_audit_logs_action", "audit_logs", ["action"])
    op.create_index("ix_audit_logs_resource_type", "audit_logs", ["resource_type"])
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])
    op.create_index("idx_audit_logs_tenant_created", "audit_logs", ["tenant_id", "workspace_id", "created_at"])
    op.create_index("idx_audit_logs_resource", "audit_logs", ["resource_type", "resource_id"])

    op.add_column("candidates", sa.Column("created_by_user_id", sa.String(64), nullable=True))
    op.create_index("ix_candidates_created_by_user_id", "candidates", ["created_by_user_id"])

    op.add_column(
        "organizations",
        sa.Column("require_four_eyes", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "organizations",
        sa.Column("require_four_eyes_pr", sa.Boolean(), nullable=False, server_default=sa.false()),
    )

    if bind.dialect.name == "postgresql":
        bind.execute(sa.text('ALTER TABLE "audit_logs" ENABLE ROW LEVEL SECURITY'))
        bind.execute(sa.text('ALTER TABLE "audit_logs" FORCE ROW LEVEL SECURITY'))
        bind.execute(sa.text('DROP POLICY IF EXISTS tenant_workspace_isolation ON "audit_logs"'))
        bind.execute(
            sa.text(
                'CREATE POLICY tenant_workspace_isolation ON "audit_logs" '
                "USING ("
                "tenant_id = current_setting('app.tenant_id', true) "
                "AND workspace_id = current_setting('app.workspace_id', true)"
                ") "
                "WITH CHECK ("
                "tenant_id = current_setting('app.tenant_id', true) "
                "AND workspace_id = current_setting('app.workspace_id', true)"
                ")"
            )
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.execute(sa.text('DROP POLICY IF EXISTS tenant_workspace_isolation ON "audit_logs"'))
        bind.execute(sa.text('ALTER TABLE "audit_logs" NO FORCE ROW LEVEL SECURITY'))
        bind.execute(sa.text('ALTER TABLE "audit_logs" DISABLE ROW LEVEL SECURITY'))

    op.drop_column("organizations", "require_four_eyes_pr")
    op.drop_column("organizations", "require_four_eyes")

    op.drop_index("ix_candidates_created_by_user_id", table_name="candidates")
    op.drop_column("candidates", "created_by_user_id")

    op.drop_table("audit_logs")
