"""Persist bounded authentication rate-limit counters."""
from alembic import op
import sqlalchemy as sa


revision = "0032_auth_rate_limit_buckets"
down_revision = "0031_session_family_id"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "auth_rate_limit_buckets",
        sa.Column("bucket_key", sa.String(length=64), primary_key=True),
        sa.Column("window_started_at", sa.DateTime(), nullable=False),
        sa.Column("reset_at", sa.DateTime(), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "attempt_count >= 0",
            name="ck_auth_rate_limit_attempt_count",
        ),
    )
    op.create_index(
        "ix_auth_rate_limit_buckets_reset_at",
        "auth_rate_limit_buckets",
        ["reset_at"],
        unique=False,
    )


def downgrade():
    op.drop_index(
        "ix_auth_rate_limit_buckets_reset_at",
        table_name="auth_rate_limit_buckets",
    )
    op.drop_table("auth_rate_limit_buckets")
