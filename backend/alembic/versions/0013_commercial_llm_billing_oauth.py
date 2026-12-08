"""Phase 4 commercialization: tenant_llm_configs, usage_records, prompt_templates, data_deletion_requests + PG RLS.

Revision ID: 0013_commercial_llm_billing_oauth
Revises: 0012_async_jobs_and_outbox
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0013_commercial_llm_billing_oauth"
down_revision: str | None = "0012_async_jobs_and_outbox"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json_type() -> sa.JSON:
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    bind = op.get_bind()
    json_t = _json_type()

    op.create_table(
        "tenant_llm_configs",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.String(64),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("provider", sa.String(32), nullable=False, server_default="deepseek"),
        sa.Column("model", sa.String(128), nullable=False, server_default="deepseek-chat"),
        sa.Column("base_url", sa.Text(), nullable=False, server_default=""),
        sa.Column("fallback_provider", sa.String(32), nullable=True),
        sa.Column("fallback_model", sa.String(128), nullable=True),
        sa.Column("api_key_encrypted", sa.Text(), nullable=False, server_default=""),
        sa.Column("use_byok", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("daily_token_limit", sa.Integer(), nullable=True),
        sa.Column("monthly_budget_usd", sa.Float(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("updated_by", sa.String(64), nullable=False, server_default="system"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_tenant_llm_configs_tenant_id", "tenant_llm_configs", ["tenant_id"])

    op.create_table(
        "usage_records",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("workspace_id", sa.String(64), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("operation", sa.String(48), nullable=False, server_default="generate_draft"),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("completion_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=False, server_default="0"),
        sa.Column("used_byok", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("prompt_template_version", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_usage_records_tenant_id", "usage_records", ["tenant_id"])
    op.create_index("ix_usage_records_workspace_id", "usage_records", ["workspace_id"])
    op.create_index("ix_usage_records_provider", "usage_records", ["provider"])
    op.create_index("ix_usage_records_created_at", "usage_records", ["created_at"])
    op.create_index("idx_usage_records_tenant_created", "usage_records", ["tenant_id", "workspace_id", "created_at"])

    op.create_table(
        "prompt_templates",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=True),
        sa.Column("workspace_id", sa.String(64), nullable=True),
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("description", sa.String(256), nullable=False, server_default=""),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by", sa.String(64), nullable=False, server_default="system"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "key", "version", name="uq_prompt_templates_tenant_key_ver"),
    )
    op.create_index("ix_prompt_templates_tenant_id", "prompt_templates", ["tenant_id"])
    op.create_index("ix_prompt_templates_workspace_id", "prompt_templates", ["workspace_id"])
    op.create_index("ix_prompt_templates_key", "prompt_templates", ["key"])

    op.create_table(
        "data_deletion_requests",
        sa.Column("confirmation_code", sa.String(64), primary_key=True),
        sa.Column("threads_user_id", sa.String(128), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="COMPLETED"),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("detail", json_t, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_data_deletion_requests_threads_user_id", "data_deletion_requests", ["threads_user_id"])

    op.add_column("candidates", sa.Column("prompt_template_version", sa.String(64), nullable=True))

    if bind.dialect.name == "postgresql":
        # Private dual-key RLS on usage_records
        bind.execute(sa.text('ALTER TABLE "usage_records" ENABLE ROW LEVEL SECURITY'))
        bind.execute(sa.text('ALTER TABLE "usage_records" FORCE ROW LEVEL SECURITY'))
        bind.execute(sa.text('DROP POLICY IF EXISTS tenant_workspace_isolation ON "usage_records"'))
        bind.execute(
            sa.text(
                'CREATE POLICY tenant_workspace_isolation ON "usage_records" '
                "USING (tenant_id = current_setting('app.tenant_id', true) AND workspace_id = current_setting('app.workspace_id', true)) "
                "WITH CHECK (tenant_id = current_setting('app.tenant_id', true) AND workspace_id = current_setting('app.workspace_id', true))"
            )
        )
        # Shared-or-private RLS on prompt_templates
        bind.execute(sa.text('ALTER TABLE "prompt_templates" ENABLE ROW LEVEL SECURITY'))
        bind.execute(sa.text('ALTER TABLE "prompt_templates" FORCE ROW LEVEL SECURITY'))
        bind.execute(sa.text('DROP POLICY IF EXISTS tenant_workspace_isolation ON "prompt_templates"'))
        bind.execute(
            sa.text(
                'CREATE POLICY tenant_workspace_isolation ON "prompt_templates" '
                "USING (tenant_id IS NULL OR (tenant_id = current_setting('app.tenant_id', true) AND workspace_id = current_setting('app.workspace_id', true))) "
                "WITH CHECK (tenant_id = current_setting('app.tenant_id', true) AND workspace_id = current_setting('app.workspace_id', true))"
            )
        )
        # Tenant-only RLS on tenant_llm_configs
        bind.execute(sa.text('ALTER TABLE "tenant_llm_configs" ENABLE ROW LEVEL SECURITY'))
        bind.execute(sa.text('ALTER TABLE "tenant_llm_configs" FORCE ROW LEVEL SECURITY'))
        bind.execute(sa.text('DROP POLICY IF EXISTS tenant_workspace_isolation ON "tenant_llm_configs"'))
        bind.execute(
            sa.text(
                'CREATE POLICY tenant_workspace_isolation ON "tenant_llm_configs" '
                "USING (tenant_id = current_setting('app.tenant_id', true)) "
                "WITH CHECK (tenant_id = current_setting('app.tenant_id', true))"
            )
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for tbl in ("usage_records", "prompt_templates", "tenant_llm_configs"):
            bind.execute(sa.text(f'DROP POLICY IF EXISTS tenant_workspace_isolation ON "{tbl}"'))
            bind.execute(sa.text(f'ALTER TABLE "{tbl}" NO FORCE ROW LEVEL SECURITY'))
            bind.execute(sa.text(f'ALTER TABLE "{tbl}" DISABLE ROW LEVEL SECURITY'))

    op.drop_column("candidates", "prompt_template_version")
    op.drop_table("data_deletion_requests")
    op.drop_table("prompt_templates")
    op.drop_table("usage_records")
    op.drop_table("tenant_llm_configs")
