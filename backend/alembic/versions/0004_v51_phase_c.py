"""PRD-v5.1 Phase C schema upgrade: PostMemory, PostComment, DailyFollowerSnapshot, and PublishTask/ElementFeedback fields."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_v51_phase_c"
down_revision: Union[str, None] = "0003_v51_phase_b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "post_memories",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("account_id", sa.String(length=64), sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("persona_id", sa.String(length=64), sa.ForeignKey("personas.id", ondelete="SET NULL"), nullable=True),
        sa.Column(
            "publish_task_id", sa.String(length=64), sa.ForeignKey("publish_tasks.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column("threads_post_id", sa.String(length=128), nullable=True),
        sa.Column("source_type", sa.String(length=32), nullable=False, server_default="PUBLISHED_POST"),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("extracted_facts", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("storyline_tag", sa.String(length=128), nullable=True),
        sa.Column("opening_line", sa.String(length=256), nullable=True),
        sa.Column("insertion_phrase", sa.String(length=256), nullable=True),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("deleted_reason", sa.Text(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("idx_post_memories_account_created", "post_memories", ["account_id", "created_at"])

    op.create_table(
        "post_comments",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column(
            "publish_task_id", sa.String(length=64), sa.ForeignKey("publish_tasks.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("account_id", sa.String(length=64), sa.ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("threads_post_id", sa.String(length=128), nullable=False),
        sa.Column("threads_comment_id", sa.String(length=128), nullable=False, unique=True),
        sa.Column("author_username", sa.String(length=128), nullable=False, server_default="unknown"),
        sa.Column("comment_text", sa.Text(), nullable=False),
        sa.Column("is_skepticism", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="PENDING"),
        sa.Column("reply_draft", sa.Text(), nullable=True),
        sa.Column("reply_qc_passed", sa.Boolean(), nullable=True),
        sa.Column("reply_qc_issues", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("approved_by", sa.String(length=128), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("replied_threads_id", sa.String(length=128), nullable=True),
        sa.Column("replied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("idx_post_comments_task_status", "post_comments", ["publish_task_id", "status"])

    op.create_table(
        "daily_follower_snapshots",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("account_id", sa.String(length=64), sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("snapshot_date", sa.Date(), nullable=False),
        sa.Column("followers_count", sa.Integer(), nullable=False),
        sa.Column("delta_followers", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("account_id", "snapshot_date", name="uq_daily_follower_account_date"),
    )
    op.create_index("idx_daily_followers_account_date", "daily_follower_snapshots", ["account_id", "snapshot_date"])

    with op.batch_alter_table("publish_tasks") as batch_op:
        batch_op.add_column(sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column("deleted_reason", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))

    with op.batch_alter_table("element_feedbacks") as batch_op:
        batch_op.add_column(sa.Column("shares", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("element_feedbacks") as batch_op:
        batch_op.drop_column("shares")

    with op.batch_alter_table("publish_tasks") as batch_op:
        batch_op.drop_column("deleted_at")
        batch_op.drop_column("deleted_reason")
        batch_op.drop_column("is_deleted")

    op.drop_index("idx_daily_followers_account_date", table_name="daily_follower_snapshots")
    op.drop_table("daily_follower_snapshots")
    op.drop_index("idx_post_comments_task_status", table_name="post_comments")
    op.drop_table("post_comments")
    op.drop_index("idx_post_memories_account_created", table_name="post_memories")
    op.drop_table("post_memories")
