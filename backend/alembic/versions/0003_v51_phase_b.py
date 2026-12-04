"""PRD-v5.1 Phase B schema upgrade: PublishTask idempotency, jitter, retries, expiry, versions.

Revision ID: 0003_v51_phase_b
Revises: 0002_v51_phase_a
Create Date: 2026-11-30
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0003_v51_phase_b"
down_revision: str | None = "0002_v51_phase_a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("publish_tasks") as batch:
        batch.add_column(sa.Column("idempotency_key", sa.String(128), nullable=True))
        batch.add_column(sa.Column("jitter_minutes", sa.Integer(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("latest_publish_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("max_retries", sa.Integer(), nullable=False, server_default="3"))
        batch.add_column(sa.Column("brand_version", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("persona_version", sa.Integer(), nullable=True))
        batch.create_unique_constraint("uq_publish_tasks_idempotency_key", ["idempotency_key"])


def downgrade() -> None:
    with op.batch_alter_table("publish_tasks") as batch:
        batch.drop_constraint("uq_publish_tasks_idempotency_key", type_="unique")
        batch.drop_column("persona_version")
        batch.drop_column("brand_version")
        batch.drop_column("max_retries")
        batch.drop_column("retry_count")
        batch.drop_column("latest_publish_at")
        batch.drop_column("jitter_minutes")
        batch.drop_column("idempotency_key")
