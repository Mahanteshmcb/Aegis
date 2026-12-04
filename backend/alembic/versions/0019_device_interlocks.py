"""Persist device interlocks outside unstructured device state."""
import json

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "0019_device_interlocks"
down_revision = "0018_scene_view_bookmarks"
branch_labels = None
depends_on = None


def upgrade():
    inspector = inspect(op.get_bind())
    if not inspector.has_table("digital_twin_devices"):
        return
    columns = {column["name"] for column in inspector.get_columns("digital_twin_devices")}
    if "interlocked" not in columns:
        op.add_column(
            "digital_twin_devices",
            sa.Column("interlocked", sa.Boolean(), nullable=False, server_default=sa.false()),
        )
    if "interlock_reason" not in columns:
        op.add_column(
            "digital_twin_devices",
            sa.Column("interlock_reason", sa.String(length=500), nullable=True),
        )
    if "interlock_updated_at" not in columns:
        op.add_column(
            "digital_twin_devices",
            sa.Column("interlock_updated_at", sa.DateTime(), nullable=True),
        )

    connection = op.get_bind()
    for row in connection.execute(sa.text("SELECT id, state FROM digital_twin_devices")):
        state = row.state
        if isinstance(state, str):
            try:
                state = json.loads(state)
            except json.JSONDecodeError:
                state = {}
        if isinstance(state, dict) and state.get("interlocked") is True:
            reason = state.get("interlock_reason")
            connection.execute(
                sa.text(
                    "UPDATE digital_twin_devices "
                    "SET interlocked = :active, interlock_reason = :reason WHERE id = :id"
                ),
                {
                    "active": True,
                    "reason": reason if isinstance(reason, str) and reason.strip() else "Legacy interlock state",
                    "id": row.id,
                },
            )


def downgrade():
    inspector = inspect(op.get_bind())
    if not inspector.has_table("digital_twin_devices"):
        return
    columns = {column["name"] for column in inspector.get_columns("digital_twin_devices")}
    for column in ("interlock_updated_at", "interlock_reason", "interlocked"):
        if column in columns:
            op.drop_column("digital_twin_devices", column)
