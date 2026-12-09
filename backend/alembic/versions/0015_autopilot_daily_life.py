"""Daily-life autopilot: persona life_bible, account autopilot config, persona_facts, hot_topics, candidate/task fields.

Revision ID: 0015_autopilot_daily_life
Revises: 0014_platform_ops_and_compliance
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0015_autopilot_daily_life"
down_revision: str | None = "0014_platform_ops_and_compliance"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json_type() -> sa.JSON:
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    bind = op.get_bind()
    json_t = _json_type()

    # 1. Extend accounts
    with op.batch_alter_table("accounts") as batch_op:
        batch_op.add_column(
            sa.Column("autopilot_mode", sa.String(32), nullable=False, server_default="off")
        )
        batch_op.add_column(
            sa.Column("autopilot_config", json_t, nullable=False, server_default="{}")
        )

    # 2. Extend personas
    with op.batch_alter_table("personas") as batch_op:
        batch_op.add_column(
            sa.Column("life_bible", json_t, nullable=False, server_default="{}")
        )

    # 3. Extend candidates
    with op.batch_alter_table("candidates") as batch_op:
        batch_op.add_column(sa.Column("origin", sa.String(24), nullable=False, server_default="STUDIO"))
        batch_op.add_column(sa.Column("lane", sa.String(24), nullable=False, server_default="dating_story"))
        batch_op.add_column(sa.Column("topic_source", sa.String(32), nullable=True))
        batch_op.add_column(sa.Column("topic_label", sa.String(256), nullable=True))
        batch_op.add_column(sa.Column("hot_topic_id", sa.String(64), nullable=True))
        batch_op.add_column(sa.Column("risk_level", sa.String(16), nullable=False, server_default="low"))
        batch_op.add_column(sa.Column("risk_reasons", json_t, nullable=False, server_default="[]"))
        batch_op.add_column(sa.Column("introduced_facts", json_t, nullable=False, server_default="[]"))
        batch_op.add_column(sa.Column("human_edited", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column("slot_group_id", sa.String(64), nullable=True))
        batch_op.add_column(sa.Column("discard_reason", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("discarded_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_index("ix_candidates_slot_group_id", ["slot_group_id"])

    # 4. Extend publish_tasks
    with op.batch_alter_table("publish_tasks") as batch_op:
        batch_op.add_column(sa.Column("slot_key", sa.String(128), nullable=True))
        batch_op.add_column(sa.Column("approval_state", sa.String(24), nullable=False, server_default="APPROVED"))
        batch_op.add_column(sa.Column("approval_deadline_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_index("ix_publish_tasks_slot_key", ["slot_key"])

    # 5. Create persona_facts (TenantScoped)
    op.create_table(
        "persona_facts",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False, server_default="org_default"),
        sa.Column("workspace_id", sa.String(64), nullable=False, server_default="ws_default"),
        sa.Column("persona_id", sa.String(64), sa.ForeignKey("personas.id", ondelete="CASCADE"), nullable=False),
        sa.Column("account_id", sa.String(64), sa.ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("category", sa.String(32), nullable=False, server_default="event"),
        sa.Column("fact_key", sa.String(64), nullable=True),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("durability", sa.String(24), nullable=False, server_default="long_term"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_type", sa.String(32), nullable=False, server_default="manual"),
        sa.Column("source_ref_id", sa.String(64), nullable=True),
        sa.Column("status", sa.String(24), nullable=False, server_default="active"),
        sa.Column("locked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_persona_facts_tenant_id", "persona_facts", ["tenant_id"])
    op.create_index("ix_persona_facts_workspace_id", "persona_facts", ["workspace_id"])
    op.create_index("ix_persona_facts_persona_id", "persona_facts", ["persona_id"])
    op.create_index("ix_persona_facts_account_id", "persona_facts", ["account_id"])
    op.create_index("idx_persona_facts_persona_status", "persona_facts", ["persona_id", "status"])

    # 6. Create hot_topics (SharedOrTenantScoped)
    op.create_table(
        "hot_topics",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=True),
        sa.Column("workspace_id", sa.String(64), nullable=True),
        sa.Column("market", sa.String(16), nullable=False, server_default="US"),
        sa.Column("source", sa.String(32), nullable=False, server_default="manual"),
        sa.Column("title", sa.String(256), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("category", sa.String(32), nullable=False, server_default="culture"),
        sa.Column("safety_level", sa.String(16), nullable=False, server_default="safe"),
        sa.Column("status", sa.String(24), nullable=False, server_default="active"),
        sa.Column("persona_angles", json_t, nullable=False, server_default="{}"),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_hot_topics_tenant_id", "hot_topics", ["tenant_id"])
    op.create_index("ix_hot_topics_workspace_id", "hot_topics", ["workspace_id"])
    op.create_index("ix_hot_topics_market", "hot_topics", ["market"])
    op.create_index("idx_hot_topics_market_status", "hot_topics", ["market", "status", "created_at"])

    # Enable PostgreSQL RLS policies when running on PostgreSQL
    if bind.dialect.name == "postgresql":
        op.execute('ALTER TABLE "persona_facts" ENABLE ROW LEVEL SECURITY')
        op.execute('ALTER TABLE "persona_facts" FORCE ROW LEVEL SECURITY')
        op.execute(
            'CREATE POLICY tenant_workspace_isolation ON "persona_facts" '
            "USING (tenant_id = current_setting('app.tenant_id', true) AND workspace_id = current_setting('app.workspace_id', true)) "
            "WITH CHECK (tenant_id = current_setting('app.tenant_id', true) AND workspace_id = current_setting('app.workspace_id', true))"
        )
        op.execute('ALTER TABLE "hot_topics" ENABLE ROW LEVEL SECURITY')
        op.execute('ALTER TABLE "hot_topics" FORCE ROW LEVEL SECURITY')
        op.execute(
            'CREATE POLICY tenant_workspace_isolation ON "hot_topics" '
            "USING (tenant_id IS NULL OR (tenant_id = current_setting('app.tenant_id', true) AND workspace_id = current_setting('app.workspace_id', true))) "
            "WITH CHECK (tenant_id = current_setting('app.tenant_id', true) AND workspace_id = current_setting('app.workspace_id', true))"
        )


def downgrade() -> None:
    op.drop_table("hot_topics")
    op.drop_table("persona_facts")

    with op.batch_alter_table("publish_tasks") as batch_op:
        batch_op.drop_index("ix_publish_tasks_slot_key")
        batch_op.drop_column("approval_deadline_at")
        batch_op.drop_column("approval_state")
        batch_op.drop_column("slot_key")

    with op.batch_alter_table("candidates") as batch_op:
        batch_op.drop_index("ix_candidates_slot_group_id")
        batch_op.drop_column("discarded_at")
        batch_op.drop_column("discard_reason")
        batch_op.drop_column("slot_group_id")
        batch_op.drop_column("human_edited")
        batch_op.drop_column("introduced_facts")
        batch_op.drop_column("risk_reasons")
        batch_op.drop_column("risk_level")
        batch_op.drop_column("hot_topic_id")
        batch_op.drop_column("topic_label")
        batch_op.drop_column("topic_source")
        batch_op.drop_column("lane")
        batch_op.drop_column("origin")

    with op.batch_alter_table("personas") as batch_op:
        batch_op.drop_column("life_bible")

    with op.batch_alter_table("accounts") as batch_op:
        batch_op.drop_column("autopilot_config")
        batch_op.drop_column("autopilot_mode")
