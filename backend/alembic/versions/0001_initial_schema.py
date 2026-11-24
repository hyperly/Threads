"""Initial schema for Threads Content Core (PRD-v3 P0).

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-11-23
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json_type() -> sa.JSON:
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    json_t = _json_type()

    op.create_table(
        "brands",
        sa.Column("brand_id", sa.String(64), primary_key=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("market", sa.String(32), nullable=False, server_default="US"),
        sa.Column("language", sa.String(16), nullable=False, server_default="en-US"),
        sa.Column("mission", sa.Text(), nullable=False, server_default=""),
        sa.Column("core_values", json_t, nullable=False),
        sa.Column("brand_tone", json_t, nullable=False),
        sa.Column("target_audience", sa.Text(), nullable=False, server_default=""),
        sa.Column("brand_messages", json_t, nullable=False),
        sa.Column("dos", json_t, nullable=False),
        sa.Column("donts", json_t, nullable=False),
        sa.Column("forbidden_competitors", json_t, nullable=False),
        sa.Column("safety_exclusions", json_t, nullable=False),
        sa.Column("verified_features", json_t, nullable=False),
        sa.Column("visual_assets", json_t, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "accounts",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("handle", sa.String(64), nullable=False, unique=True),
        sa.Column("display_name", sa.String(128), nullable=False),
        sa.Column("avatar_url", sa.Text(), nullable=True),
        sa.Column("oauth_access_token", sa.Text(), nullable=False, server_default=""),
        sa.Column("oauth_token_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="ACTIVE"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "personas",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("persona_key", sa.String(64), nullable=False, unique=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("brand_id", sa.String(64), sa.ForeignKey("brands.brand_id", ondelete="SET NULL"), nullable=True),
        sa.Column("account_id", sa.String(64), sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=True),
        sa.Column("confirmation_status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("backstory", sa.Text(), nullable=False, server_default=""),
        sa.Column("personality_traits", json_t, nullable=False),
        sa.Column("tone_instructions", sa.Text(), nullable=False, server_default=""),
        sa.Column("writing_style", json_t, nullable=False),
        sa.Column("allowed_genres", json_t, nullable=False),
        sa.Column("allowed_skeletons", json_t, nullable=False),
        sa.Column("must_avoid_topics", json_t, nullable=False),
        sa.Column("pr_ratio_cap", sa.Float(), nullable=False, server_default="0.25"),
        sa.Column("publish_policy", json_t, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "reference_cases",
        sa.Column("case_id", sa.String(64), primary_key=True),
        sa.Column("title_zh", sa.String(255), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("author", sa.String(128), nullable=False),
        sa.Column("post_date", sa.Date(), nullable=False),
        sa.Column("market", sa.String(32), nullable=False, server_default="US"),
        sa.Column("language", sa.String(16), nullable=False, server_default="en"),
        sa.Column("human_confirmation", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="CANDIDATE"),
        sa.Column("source", json_t, nullable=False),
        sa.Column("assessment", json_t, nullable=False),
        sa.Column("form", sa.String(64), nullable=False),
        sa.Column("valence", sa.String(16), nullable=False),
        sa.Column("legacy_archetype", sa.String(64), nullable=True),
        sa.Column("usage_scope", sa.String(32), nullable=False),
        sa.Column("carrier", sa.String(32), nullable=False, server_default="无"),
        sa.Column("insertion", sa.String(32), nullable=False),
        sa.Column("insertion_note", sa.Text(), nullable=True),
        sa.Column("constraints", json_t, nullable=False),
        sa.Column("has_unresolved_conflict", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("usage_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("idx_ref_cases_usage", "reference_cases", ["usage_scope", "insertion", "status"])

    op.create_table(
        "case_elements",
        sa.Column("element_id", sa.String(128), primary_key=True),
        sa.Column(
            "case_id",
            sa.String(64),
            sa.ForeignKey("reference_cases.case_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("mechanism", sa.Text(), nullable=False),
        sa.Column("pattern", sa.Text(), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=False),
        sa.Column("use_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reject_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("skeptic_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("pending_constraint_suggestions", json_t, nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("idx_elements_lookup", "case_elements", ["role", "last_used_at"])

    op.create_table(
        "case_admission_audits",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("case_id", sa.String(64), nullable=False, index=True),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("cl1_passed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("cl1_results", json_t, nullable=False),
        sa.Column("cl2_answers", json_t, nullable=True),
        sa.Column("override_failed_items", json_t, nullable=True),
        sa.Column("override_reason", sa.Text(), nullable=True),
        sa.Column("operator", sa.String(64), nullable=False, server_default="system"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "candidates",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("account_id", sa.String(64), sa.ForeignKey("accounts.id"), nullable=True),
        sa.Column("persona_id", sa.String(64), sa.ForeignKey("personas.id"), nullable=True),
        sa.Column("genre", sa.String(32), nullable=False),
        sa.Column("post_type", sa.String(32), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("asset_payload", json_t, nullable=True),
        sa.Column("rendered_asset_url", sa.Text(), nullable=True),
        sa.Column("embed_carrier", sa.String(32), nullable=False, server_default="无"),
        sa.Column("fit_point", sa.Text(), nullable=True),
        sa.Column("references_data", json_t, nullable=False),
        sa.Column("inherited_constraints", json_t, nullable=False),
        sa.Column("is_concept", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("needs_product_check", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("product_check_confirmed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("downgrade_reason", sa.Text(), nullable=True),
        sa.Column("comment_angles", json_t, nullable=False),
        sa.Column("ai_flavor_score", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("gate_report", json_t, nullable=True),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="PENDING_REVIEW"),
        sa.Column("rejection_reason", json_t, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("idx_candidates_status", "candidates", ["review_status", "created_at"])

    op.create_table(
        "publish_tasks",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("candidate_id", sa.String(64), sa.ForeignKey("candidates.id"), nullable=True),
        sa.Column("account_id", sa.String(64), sa.ForeignKey("accounts.id"), nullable=True),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="SCHEDULED"),
        sa.Column("threads_container_id", sa.String(128), nullable=True),
        sa.Column("threads_post_id", sa.String(128), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("idx_publish_tasks_schedule", "publish_tasks", ["status", "scheduled_at"])

    op.create_table(
        "element_feedbacks",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("publish_task_id", sa.String(64), sa.ForeignKey("publish_tasks.id"), nullable=True),
        sa.Column("threads_post_id", sa.String(128), nullable=False),
        sa.Column("post_age_days", sa.Integer(), nullable=False),
        sa.Column("views", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("likes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("replies", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reposts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("quotes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("has_audience_skepticism", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("element_feedbacks")
    op.drop_index("idx_publish_tasks_schedule", table_name="publish_tasks")
    op.drop_table("publish_tasks")
    op.drop_index("idx_candidates_status", table_name="candidates")
    op.drop_table("candidates")
    op.drop_table("case_admission_audits")
    op.drop_index("idx_elements_lookup", table_name="case_elements")
    op.drop_table("case_elements")
    op.drop_index("idx_ref_cases_usage", table_name="reference_cases")
    op.drop_table("reference_cases")
    op.drop_table("personas")
    op.drop_table("accounts")
    op.drop_table("brands")
