"""Skill integration migration: add insertion_language_samples table."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0005_skill_integration"
down_revision: Union[str, None] = "0004_v51_phase_c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "insertion_language_samples",
        sa.Column("sample_id", sa.String(length=32), primary_key=True),
        sa.Column("brand_source", sa.String(length=64), nullable=False, server_default="Duet"),
        sa.Column("is_team_template", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("author", sa.String(length=128), nullable=True),
        sa.Column("published_label", sa.String(length=64), nullable=True),
        sa.Column("excerpt", sa.Text(), nullable=False),
        sa.Column("mention_pattern", sa.String(length=128), nullable=False, server_default=""),
        sa.Column("mention_position", sa.String(length=128), nullable=False, server_default=""),
        sa.Column("tone", sa.String(length=128), nullable=False, server_default=""),
        sa.Column("why_natural", sa.Text(), nullable=False, server_default=""),
        sa.Column("reusable_rule", sa.Text(), nullable=False, server_default=""),
        sa.Column("avoid", sa.Text(), nullable=False, server_default=""),
        sa.Column("use_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("insertion_language_samples")
