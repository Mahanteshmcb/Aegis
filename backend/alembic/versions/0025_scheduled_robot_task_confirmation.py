"""Persist operator confirmation for scheduled robotics tasks."""
from alembic import op
import sqlalchemy as sa


revision = "0025_scheduled_robot_task_confirmation"
down_revision = "0024_automation_job_confirmation"
branch_labels = None
depends_on = None


def _has_column(table_name, column_name):
    inspector = sa.inspect(op.get_bind())
    return inspector.has_table(table_name) and column_name in {
        column["name"] for column in inspector.get_columns(table_name)
    }


def upgrade():
    if (
        sa.inspect(op.get_bind()).has_table("scheduled_robotic_tasks")
        and not _has_column("scheduled_robotic_tasks", "operator_confirmed")
    ):
        op.add_column(
            "scheduled_robotic_tasks",
            sa.Column(
                "operator_confirmed",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
        )


def downgrade():
    if _has_column("scheduled_robotic_tasks", "operator_confirmed"):
        op.drop_column("scheduled_robotic_tasks", "operator_confirmed")
