"""Add persisted alert workflow fields."""

from alembic import op
import sqlalchemy as sa


revision = "0035_alert_workflow"
down_revision = "0034_scene_templates"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("system_alerts"):
        return
    columns = {column["name"] for column in inspector.get_columns("system_alerts")}
    if "status" not in columns:
        op.add_column("system_alerts", sa.Column("status", sa.String(length=32), nullable=False, server_default="active"))
    if "assigned_to" not in columns:
        op.add_column("system_alerts", sa.Column("assigned_to", sa.Integer(), nullable=True))
    if "resolved_at" not in columns:
        op.add_column("system_alerts", sa.Column("resolved_at", sa.DateTime(), nullable=True))
    if "outcome" not in columns:
        op.add_column("system_alerts", sa.Column("outcome", sa.JSON(), nullable=False, server_default="{}"))

    indexes = {index["name"] for index in sa.inspect(op.get_bind()).get_indexes("system_alerts")}
    if "ix_system_alerts_status" not in indexes:
        op.create_index("ix_system_alerts_status", "system_alerts", ["status"])


def downgrade():
    op.drop_index("ix_system_alerts_status", table_name="system_alerts")
    with op.batch_alter_table("system_alerts") as batch_op:
        batch_op.drop_column("outcome")
        batch_op.drop_column("resolved_at")
        batch_op.drop_column("assigned_to")
        batch_op.drop_column("status")
