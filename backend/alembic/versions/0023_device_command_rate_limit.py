"""Persist per-device command rate-limit reservations."""
from alembic import op
import sqlalchemy as sa


revision = "0023_device_command_rate_limit"
down_revision = "0022_recommendation_feedback"
branch_labels = None
depends_on = None


def _has_column(table_name, column_name):
    inspector = sa.inspect(op.get_bind())
    return inspector.has_table(table_name) and column_name in {
        column["name"] for column in inspector.get_columns(table_name)
    }


def upgrade():
    for table_name in ("digital_twin_devices", "automation_devices"):
        if not _has_column(table_name, "last_command_at"):
            if sa.inspect(op.get_bind()).has_table(table_name):
                op.add_column(
                    table_name,
                    sa.Column("last_command_at", sa.DateTime(), nullable=True),
                )


def downgrade():
    for table_name in ("automation_devices", "digital_twin_devices"):
        if _has_column(table_name, "last_command_at"):
            op.drop_column(table_name, "last_command_at")
