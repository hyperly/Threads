"""P0 UX & Scheduling: accounts.schedule_config, personas.pr_ratio_cap default 0.20, case_usage_logs table."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0007_p0_ux_and_scheduling"
down_revision: Union[str, None] = "0006_medium_fixes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("accounts") as batch_op:
        batch_op.add_column(
            sa.Column(
                "schedule_config",
                sa.JSON(),
                nullable=False,
                server_default=sa.text(
                    """'{"posts_per_day": 1, "window_start": "19:00", "window_end": "21:00", "randomize_in_window": true}'"""
                ),
            )
        )

    with op.batch_alter_table("personas") as batch_op:
        batch_op.alter_column(
            "pr_ratio_cap",
            existing_type=sa.Float(),
            nullable=False,
            server_default="0.20",
        )

    op.create_table(
        "case_usage_logs",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column(
            "case_id",
            sa.String(length=64),
            sa.ForeignKey("reference_cases.case_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "account_id",
            sa.String(length=64),
            sa.ForeignKey("accounts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "candidate_id",
            sa.String(length=64),
            sa.ForeignKey("candidates.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "publish_task_id",
            sa.String(length=64),
            sa.ForeignKey("publish_tasks.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("threads_post_id", sa.String(length=128), nullable=True),
        sa.Column("post_type", sa.String(length=32), nullable=False, server_default="日常贴"),
        sa.Column("body_preview", sa.String(length=280), nullable=False, server_default=""),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("case_id", "publish_task_id", name="uq_case_usage_case_task"),
    )
    op.create_index("ix_case_usage_logs_case_id", "case_usage_logs", ["case_id"])
    op.create_index("ix_case_usage_logs_used_at", "case_usage_logs", ["used_at"])


def downgrade() -> None:
    op.drop_index("ix_case_usage_logs_used_at", table_name="case_usage_logs")
    op.drop_index("ix_case_usage_logs_case_id", table_name="case_usage_logs")
    op.drop_table("case_usage_logs")

    with op.batch_alter_table("personas") as batch_op:
        batch_op.alter_column(
            "pr_ratio_cap",
            existing_type=sa.Float(),
            nullable=False,
            server_default="0.25",
        )

    with op.batch_alter_table("accounts") as batch_op:
        batch_op.drop_column("schedule_config")
