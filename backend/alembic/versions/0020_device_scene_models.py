"""Persist allowlisted scene model selections on digital-twin devices."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "0020_device_scene_models"
down_revision = "0019_device_interlocks"
branch_labels = None
depends_on = None


def upgrade():
    inspector = inspect(op.get_bind())
    if not inspector.has_table("digital_twin_devices"):
        return
    columns = {column["name"] for column in inspector.get_columns("digital_twin_devices")}
    if "scene_model" not in columns:
        op.add_column(
            "digital_twin_devices",
            sa.Column("scene_model", sa.String(length=40), nullable=False, server_default="procedural"),
        )


def downgrade():
    inspector = inspect(op.get_bind())
    if inspector.has_table("digital_twin_devices"):
        columns = {column["name"] for column in inspector.get_columns("digital_twin_devices")}
        if "scene_model" in columns:
            op.drop_column("digital_twin_devices", "scene_model")
