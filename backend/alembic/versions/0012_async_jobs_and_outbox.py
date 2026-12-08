"""Phase 3 async engine: persistent jobs queue, server-side generation_plans, outbox_events + PG RLS.

Revision ID: 0012_async_jobs_and_outbox
Revises: 0011_audit_logs_and_governance
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0012_async_jobs_and_outbox"
down_revision: str | None = "0011_audit_logs_and_governance"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json_type() -> sa.JSON:
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


_NEW_RLS_TABLES = ("jobs", "generation_plans", "outbox_events")


def upgrade() -> None:
    bind = op.get_bind()
    json_t = _json_type()

    op.create_table(
        "jobs",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("workspace_id", sa.String(64), nullable=False),
        sa.Column("job_type", sa.String(48), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="QUEUED"),
        sa.Column("stage", sa.String(32), nullable=False, server_default="queued"),
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("idempotency_key", sa.String(128), nullable=True),
        sa.Column("payload", json_t, nullable=False),
        sa.Column("result", json_t, nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("run_after", sa.DateTime(timezone=True), nullable=False),
        sa.Column("locked_by", sa.String(128), nullable=True),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_user_id", sa.String(64), nullable=True),
        sa.Column("quota_reserved", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_jobs_tenant_idem"),
    )
    op.create_index("ix_jobs_tenant_id", "jobs", ["tenant_id"])
    op.create_index("ix_jobs_workspace_id", "jobs", ["workspace_id"])
    op.create_index("ix_jobs_job_type", "jobs", ["job_type"])
    op.create_index("ix_jobs_status", "jobs", ["status"])
    op.create_index("ix_jobs_created_by_user_id", "jobs", ["created_by_user_id"])
    op.create_index("idx_jobs_poll", "jobs", ["status", "run_after", "job_type"])

    op.create_table(
        "generation_plans",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("workspace_id", sa.String(64), nullable=False),
        sa.Column("brand_id", sa.String(64), nullable=False),
        sa.Column("persona_id", sa.String(64), nullable=True),
        sa.Column("account_id", sa.String(64), nullable=True),
        sa.Column("genre", sa.String(32), nullable=False),
        sa.Column("topic", sa.Text(), nullable=False, server_default=""),
        sa.Column("plan_payload", json_t, nullable=False),
        sa.Column("created_by_user_id", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_generation_plans_tenant_id", "generation_plans", ["tenant_id"])
    op.create_index("ix_generation_plans_workspace_id", "generation_plans", ["workspace_id"])
    op.create_index("ix_generation_plans_brand_id", "generation_plans", ["brand_id"])

    op.create_table(
        "outbox_events",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("workspace_id", sa.String(64), nullable=False),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("aggregate_type", sa.String(64), nullable=False),
        sa.Column("aggregate_id", sa.String(128), nullable=False),
        sa.Column("payload", json_t, nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="PENDING"),
        sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_outbox_events_tenant_id", "outbox_events", ["tenant_id"])
    op.create_index("ix_outbox_events_workspace_id", "outbox_events", ["workspace_id"])
    op.create_index("ix_outbox_events_event_type", "outbox_events", ["event_type"])
    op.create_index("ix_outbox_events_aggregate_id", "outbox_events", ["aggregate_id"])
    op.create_index("ix_outbox_events_status", "outbox_events", ["status"])
    op.create_index("idx_outbox_status_created", "outbox_events", ["status", "created_at"])

    if bind.dialect.name == "postgresql":
        for tbl in _NEW_RLS_TABLES:
            bind.execute(sa.text(f'ALTER TABLE "{tbl}" ENABLE ROW LEVEL SECURITY'))
            bind.execute(sa.text(f'ALTER TABLE "{tbl}" FORCE ROW LEVEL SECURITY'))
            bind.execute(sa.text(f'DROP POLICY IF EXISTS tenant_workspace_isolation ON "{tbl}"'))
            bind.execute(
                sa.text(
                    f'CREATE POLICY tenant_workspace_isolation ON "{tbl}" '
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
        for tbl in _NEW_RLS_TABLES:
            bind.execute(sa.text(f'DROP POLICY IF EXISTS tenant_workspace_isolation ON "{tbl}"'))
            bind.execute(sa.text(f'ALTER TABLE "{tbl}" NO FORCE ROW LEVEL SECURITY'))
            bind.execute(sa.text(f'ALTER TABLE "{tbl}" DISABLE ROW LEVEL SECURITY'))

    op.drop_table("outbox_events")
    op.drop_table("generation_plans")
    op.drop_table("jobs")
