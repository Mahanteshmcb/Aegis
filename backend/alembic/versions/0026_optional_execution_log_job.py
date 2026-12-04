"""Allow execution logs for standalone equipment commands."""
from alembic import op
import sqlalchemy as sa


revision = "0026_optional_execution_log_job"
down_revision = "0025_scheduled_robot_task_confirmation"
branch_labels = None
depends_on = None


def _job_id_column():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("automation_execution_logs"):
        return None
    return next(
        (
            column
            for column in inspector.get_columns("automation_execution_logs")
            if column["name"] == "job_id"
        ),
        None,
    )


def upgrade():
    job_id = _job_id_column()
    if job_id is not None and not job_id["nullable"]:
        with op.batch_alter_table("automation_execution_logs") as batch_op:
            batch_op.alter_column(
                "job_id",
                existing_type=sa.Integer(),
                nullable=True,
            )


def downgrade():
    job_id = _job_id_column()
    if job_id is not None and job_id["nullable"]:
        with op.batch_alter_table("automation_execution_logs") as batch_op:
            batch_op.alter_column(
                "job_id",
                existing_type=sa.Integer(),
                nullable=False,
            )
