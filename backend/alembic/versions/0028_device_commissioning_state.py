"""Track whether command-capable devices have completed commissioning."""
from alembic import op
import sqlalchemy as sa


revision = "0028_device_commissioning_state"
down_revision = "0027_hvac_schedule_confirmation"
branch_labels = None
depends_on = None


def _has_column(table_name, column_name):
    inspector = sa.inspect(op.get_bind())
    return inspector.has_table(table_name) and column_name in {
        column["name"] for column in inspector.get_columns(table_name)
    }


def upgrade():
    for table_name in ("digital_twin_devices", "automation_devices"):
        if not _has_column(table_name, "commissioned") and sa.inspect(
            op.get_bind()
        ).has_table(table_name):
            op.add_column(
                table_name,
                sa.Column(
                    "commissioned",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                ),
            )


def downgrade():
    for table_name in ("automation_devices", "digital_twin_devices"):
        if _has_column(table_name, "commissioned"):
            op.drop_column(table_name, "commissioned")
