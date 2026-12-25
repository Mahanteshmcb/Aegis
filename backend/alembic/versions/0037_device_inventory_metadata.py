"""Add equipment inventory calibration and service metadata."""

from alembic import op
import sqlalchemy as sa


revision = "0037_device_inventory_metadata"
down_revision = "0036_zone_targets_archive"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("digital_twin_devices"):
        return
    columns = {column["name"] for column in inspector.get_columns("digital_twin_devices")}

    for name, column_type in (
        ("serial_number", sa.String(length=100)),
        ("location_label", sa.String(length=255)),
    ):
        if name not in columns:
            op.add_column("digital_twin_devices", sa.Column(name, column_type, nullable=True))

    for name in (
        "installed_at",
        "calibration_at",
        "calibration_due_at",
        "service_at",
        "service_due_at",
    ):
        if name not in columns:
            op.add_column("digital_twin_devices", sa.Column(name, sa.DateTime(), nullable=True))

    if "service_history" not in columns:
        op.add_column(
            "digital_twin_devices",
            sa.Column("service_history", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        )


def downgrade():
    with op.batch_alter_table("digital_twin_devices") as batch_op:
        batch_op.drop_column("service_history")
        batch_op.drop_column("service_due_at")
        batch_op.drop_column("service_at")
        batch_op.drop_column("calibration_due_at")
        batch_op.drop_column("calibration_at")
        batch_op.drop_column("installed_at")
        batch_op.drop_column("location_label")
        batch_op.drop_column("serial_number")
