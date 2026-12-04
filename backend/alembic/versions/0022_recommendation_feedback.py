"""Persist consent-aware, tenant-scoped recommendation feedback."""
from alembic import op
import sqlalchemy as sa


revision = "0022_recommendation_feedback"
down_revision = "0021_safety_rule_governance"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "recommendation_feedback",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("actor_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("actor_email", sa.String(length=255), nullable=False),
        sa.Column("recommendation_id", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("consent_to_evaluation", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("evidence_references", sa.JSON(), nullable=False),
        sa.Column("recommendation_snapshot", sa.JSON(), nullable=True),
        sa.Column("correction_of_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("retention_until", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "action IN ('accept', 'reject', 'defer')",
            name="ck_recommendation_feedback_action",
        ),
    )
    op.create_index(
        "ix_recommendation_feedback_tenant_id",
        "recommendation_feedback",
        ["tenant_id"],
    )
    op.create_index(
        "ix_recommendation_feedback_actor_user_id",
        "recommendation_feedback",
        ["actor_user_id"],
    )
    op.create_index(
        "ix_recommendation_feedback_recommendation_id",
        "recommendation_feedback",
        ["recommendation_id"],
    )
    op.create_index(
        "ix_recommendation_feedback_retention_until",
        "recommendation_feedback",
        ["retention_until"],
    )
    op.create_index(
        "ix_recommendation_feedback_tenant_actor_created",
        "recommendation_feedback",
        ["tenant_id", "actor_user_id", "created_at"],
    )


def downgrade():
    op.drop_index(
        "ix_recommendation_feedback_tenant_actor_created",
        table_name="recommendation_feedback",
    )
    op.drop_index(
        "ix_recommendation_feedback_retention_until",
        table_name="recommendation_feedback",
    )
    op.drop_index(
        "ix_recommendation_feedback_recommendation_id",
        table_name="recommendation_feedback",
    )
    op.drop_index(
        "ix_recommendation_feedback_actor_user_id",
        table_name="recommendation_feedback",
    )
    op.drop_index(
        "ix_recommendation_feedback_tenant_id",
        table_name="recommendation_feedback",
    )
    op.drop_table("recommendation_feedback")
