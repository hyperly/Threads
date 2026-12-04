"""PRD-v5.1 Phase A schema upgrade: Brand Pack versioning, Market Pack, Test API, Candidate history.

Revision ID: 0002_v51_phase_a
Revises: 0001_initial_schema
Create Date: 2026-11-30
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0002_v51_phase_a"
down_revision: str | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json_type() -> sa.JSON:
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    json_t = _json_type()

    # 1. Extend brands table for PRD-v5.1 §1.4 Brand Pack interface
    with op.batch_alter_table("brands") as batch:
        batch.add_column(sa.Column("category", sa.String(128), nullable=False, server_default="Dating app"))
        batch.add_column(sa.Column("website", sa.Text(), nullable=False, server_default=""))
        batch.add_column(sa.Column("core_message", sa.Text(), nullable=False, server_default=""))
        batch.add_column(sa.Column("value_explanation", sa.Text(), nullable=False, server_default=""))
        batch.add_column(sa.Column("key_difference", sa.Text(), nullable=False, server_default=""))
        batch.add_column(sa.Column("banned_phrases", json_t, nullable=False, server_default="[]"))
        batch.add_column(sa.Column("banned_tones", json_t, nullable=False, server_default="[]"))
        batch.add_column(sa.Column("allowed_insertion_modes", json_t, nullable=False, server_default="[]"))
        batch.add_column(sa.Column("approved_aliases", json_t, nullable=False, server_default="[]"))
        batch.add_column(sa.Column("forbidden_source_patterns", json_t, nullable=False, server_default="[]"))
        batch.add_column(sa.Column("brand_substitution_questions", json_t, nullable=False, server_default="[]"))
        batch.add_column(sa.Column("self_check_questions", json_t, nullable=False, server_default="[]"))
        batch.add_column(sa.Column("case_library_source", json_t, nullable=False, server_default="{}"))

    # 2. Extend accounts table for PRD-v5.1 ACC & API
    with op.batch_alter_table("accounts") as batch:
        batch.add_column(sa.Column("role", sa.String(32), nullable=False, server_default="日常号"))
        batch.add_column(sa.Column("tester_invite_status", sa.String(32), nullable=False, server_default="已接受"))
        batch.add_column(sa.Column("timezone", sa.String(64), nullable=False, server_default="America/New_York"))
        batch.add_column(sa.Column("brand_id", sa.String(64), nullable=True))
        batch.add_column(sa.Column("last_permission_check_at", sa.DateTime(timezone=True), nullable=True))

    # 3. Extend candidates table for PRD-v5.1 BRAND-4 / REVIEW-3 / QC-4
    with op.batch_alter_table("candidates") as batch:
        batch.add_column(sa.Column("brand_version", sa.Integer(), nullable=False, server_default="1"))
        batch.add_column(sa.Column("version_history", json_t, nullable=False, server_default="[]"))
        batch.add_column(sa.Column("brand_substitution_check", json_t, nullable=True))

    # 4. New tables: brand_versions, market_packs, meta_app_configs, api_selftest_logs
    op.create_table(
        "brand_versions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("brand_id", sa.String(64), sa.ForeignKey("brands.brand_id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("snapshot", json_t, nullable=False),
        sa.Column("change_note", sa.Text(), nullable=False, server_default=""),
        sa.Column("operator", sa.String(64), nullable=False, server_default="system"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "market_packs",
        sa.Column("market_id", sa.String(32), primary_key=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("language", sa.String(32), nullable=False, server_default="en-US"),
        sa.Column("timezones", json_t, nullable=False),
        sa.Column("compliance_notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("ai_high_freq_words", json_t, nullable=False),
        sa.Column("ai_template_phrases", json_t, nullable=False),
        sa.Column("skepticism_keywords", json_t, nullable=False),
        sa.Column("safety_exclusions", json_t, nullable=False),
        sa.Column("case_search_directions", json_t, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "meta_app_configs",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("app_name", sa.String(128), nullable=False),
        sa.Column("threads_app_id", sa.String(128), nullable=False, server_default=""),
        sa.Column("threads_app_secret", sa.Text(), nullable=False, server_default=""),
        sa.Column("redirect_uri", sa.Text(), nullable=False, server_default=""),
        sa.Column("required_scopes", json_t, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "api_selftest_logs",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("account_id", sa.String(64), nullable=True, index=True),
        sa.Column("test_type", sa.String(32), nullable=False),
        sa.Column("passed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("detail", json_t, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("api_selftest_logs")
    op.drop_table("meta_app_configs")
    op.drop_table("market_packs")
    op.drop_table("brand_versions")
    with op.batch_alter_table("candidates") as batch:
        batch.drop_column("brand_substitution_check")
        batch.drop_column("version_history")
        batch.drop_column("brand_version")
    with op.batch_alter_table("accounts") as batch:
        batch.drop_column("last_permission_check_at")
        batch.drop_column("brand_id")
        batch.drop_column("timezone")
        batch.drop_column("tester_invite_status")
        batch.drop_column("role")
    with op.batch_alter_table("brands") as batch:
        for col in (
            "case_library_source",
            "self_check_questions",
            "brand_substitution_questions",
            "forbidden_source_patterns",
            "approved_aliases",
            "allowed_insertion_modes",
            "banned_tones",
            "banned_phrases",
            "key_difference",
            "value_explanation",
            "core_message",
            "website",
            "category",
        ):
            batch.drop_column(col)
