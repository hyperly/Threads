"""SaaS Billing & Quota Metering: create workspace_subscriptions table."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0009_workspace_billing"
down_revision: Union[str, None] = "0008_users_and_rbac"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "workspace_subscriptions",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("plan_key", sa.String(length=32), nullable=False, server_default="pro"),
        sa.Column("billing_cycle", sa.String(length=16), nullable=False, server_default="monthly"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="ACTIVE"),
        sa.Column("enforce_hard_limits", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("custom_llm_quota", sa.Integer(), nullable=True),
        sa.Column("custom_accounts_limit", sa.Integer(), nullable=True),
        sa.Column("custom_publish_quota", sa.Integer(), nullable=True),
        sa.Column("custom_members_limit", sa.Integer(), nullable=True),
        sa.Column("billing_email", sa.String(length=160), nullable=False, server_default="ops@duet-team.local"),
        sa.Column("cycle_started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cycle_renews_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.String(length=64), nullable=False, server_default="system"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("workspace_subscriptions")
