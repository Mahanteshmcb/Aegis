"""Persist operator confirmation for scheduled automation jobs."""
from alembic import op
import sqlalchemy as sa


revision = "0024_automation_job_confirmation"
down_revision = "0023_device_command_rate_limit"
branch_labels = None
depends_on = None


def _has_column(table_name, column_name):
    inspector = sa.inspect(op.get_bind())
    return inspector.has_table(table_name) and column_name in {
        column["name"] for column in inspector.get_columns(table_name)
    }


def upgrade():
    if sa.inspect(op.get_bind()).has_table("automation_jobs") and not _has_column(
        "automation_jobs", "operator_confirmed"
    ):
        op.add_column(
            "automation_jobs",
            sa.Column(
                "operator_confirmed",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
        )


def downgrade():
    if _has_column("automation_jobs", "operator_confirmed"):
        op.drop_column("automation_jobs", "operator_confirmed")
