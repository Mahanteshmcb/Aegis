"""Associate access and refresh tokens with a revocable session family."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "0031_session_family_id"
down_revision = "0030_zone_foreign_key_alignment"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    if not inspector.has_table("sessions"):
        op.create_table(
            "sessions",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("tenant_id", sa.Integer(), nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("token_hash", sa.String(length=255), nullable=False),
            sa.Column("token_type", sa.String(length=50), nullable=True),
            sa.Column("expires_at", sa.DateTime(), nullable=True),
            sa.Column("revoked", sa.Boolean(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        for column_name in ("tenant_id", "user_id", "token_hash"):
            op.create_index(
                f"ix_sessions_{column_name}",
                "sessions",
                [column_name],
                unique=False,
            )

    columns = {column["name"] for column in inspect(bind).get_columns("sessions")}
    if "family_id" not in columns:
        op.add_column(
            "sessions",
            sa.Column("family_id", sa.String(length=36), nullable=True),
        )
    indexes = {index["name"] for index in inspect(bind).get_indexes("sessions")}
    if "ix_sessions_family_id" not in indexes:
        op.create_index("ix_sessions_family_id", "sessions", ["family_id"], unique=False)


def downgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    if inspector.has_table("sessions"):
        indexes = {index["name"] for index in inspector.get_indexes("sessions")}
        if "ix_sessions_family_id" in indexes:
            op.drop_index("ix_sessions_family_id", table_name="sessions")
        columns = {column["name"] for column in inspector.get_columns("sessions")}
        if "family_id" in columns:
            op.drop_column("sessions", "family_id")
