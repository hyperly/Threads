"""Phase 5 platform ops & compliance: platform_settings and support_access_grants + PG RLS.

Revision ID: 0014_platform_ops_and_compliance
Revises: 0013_commercial_llm_billing_oauth
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0014_platform_ops_and_compliance"
down_revision: str | None = "0013_commercial_llm_billing_oauth"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json_type() -> sa.JSON:
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    bind = op.get_bind()
    json_t = _json_type()

    op.create_table(
        "platform_settings",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("value", json_t, nullable=False),
        sa.Column("updated_by", sa.String(128), nullable=False, server_default="platform"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "support_access_grants",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("workspace_id", sa.String(64), nullable=False),
        sa.Column("granted_by_user_id", sa.String(64), nullable=True),
        sa.Column("granted_by_username", sa.String(128), nullable=False),
        sa.Column("support_staff_email", sa.String(160), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_support_access_grants_tenant_id", "support_access_grants", ["tenant_id"])
    op.create_index("ix_support_access_grants_workspace_id", "support_access_grants", ["workspace_id"])
    op.create_index("ix_support_access_grants_support_staff_email", "support_access_grants", ["support_staff_email"])
    op.create_index("idx_support_grants_tenant_expires", "support_access_grants", ["tenant_id", "expires_at"])

    if bind.dialect.name == "postgresql":
        bind.execute(sa.text('ALTER TABLE "support_access_grants" ENABLE ROW LEVEL SECURITY'))
        bind.execute(sa.text('ALTER TABLE "support_access_grants" FORCE ROW LEVEL SECURITY'))
        bind.execute(sa.text('DROP POLICY IF EXISTS tenant_workspace_isolation ON "support_access_grants"'))
        bind.execute(
            sa.text(
                'CREATE POLICY tenant_workspace_isolation ON "support_access_grants" '
                "USING (tenant_id = current_setting('app.tenant_id', true) AND workspace_id = current_setting('app.workspace_id', true)) "
                "WITH CHECK (tenant_id = current_setting('app.tenant_id', true) AND workspace_id = current_setting('app.workspace_id', true))"
            )
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.execute(sa.text('DROP POLICY IF EXISTS tenant_workspace_isolation ON "support_access_grants"'))
        bind.execute(sa.text('ALTER TABLE "support_access_grants" NO FORCE ROW LEVEL SECURITY'))
        bind.execute(sa.text('ALTER TABLE "support_access_grants" DISABLE ROW LEVEL SECURITY'))

    op.drop_table("support_access_grants")
    op.drop_table("platform_settings")
