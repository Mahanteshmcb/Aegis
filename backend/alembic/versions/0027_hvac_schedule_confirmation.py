"""Persist operator confirmation for HVAC schedules."""
from alembic import op
import sqlalchemy as sa


revision = "0027_hvac_schedule_confirmation"
down_revision = "0026_optional_execution_log_job"
branch_labels = None
depends_on = None


def _has_column(table_name, column_name):
    inspector = sa.inspect(op.get_bind())
    return inspector.has_table(table_name) and column_name in {
        column["name"] for column in inspector.get_columns(table_name)
    }


def upgrade():
    if sa.inspect(op.get_bind()).has_table("hvac_schedules") and not _has_column(
        "hvac_schedules", "operator_confirmed"
    ):
        op.add_column(
            "hvac_schedules",
            sa.Column(
                "operator_confirmed",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
        )


def downgrade():
    if _has_column("hvac_schedules", "operator_confirmed"):
        op.drop_column("hvac_schedules", "operator_confirmed")
