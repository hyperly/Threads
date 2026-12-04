"""Medium fixes migration: make element_feedbacks.views nullable (DATA-2)."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0006_medium_fixes"
down_revision: Union[str, None] = "0005_skill_integration"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("element_feedbacks") as batch_op:
        batch_op.alter_column("views", existing_type=sa.Integer(), nullable=True)


def downgrade() -> None:
    with op.batch_alter_table("element_feedbacks") as batch_op:
        batch_op.alter_column("views", existing_type=sa.Integer(), nullable=False, server_default="0")
