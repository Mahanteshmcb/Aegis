"""Fill core columns omitted from the original fresh-install revisions."""
from alembic import op
import sqlalchemy as sa


revision = "0029_legacy_schema_parity"
down_revision = "0028_device_commissioning_state"
branch_labels = None
depends_on = None


def _column(table_name, column_name):
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table(table_name):
        return None
    return next(
        (
            column
            for column in inspector.get_columns(table_name)
            if column["name"] == column_name
        ),
        None,
    )


def _add_column(table_name, column):
    if not sa.inspect(op.get_bind()).has_table(table_name):
        return
    if _column(table_name, column.name) is None:
        if op.get_context().dialect.name == "sqlite" and column.foreign_keys:
            column = sa.Column(
                column.name,
                column.type,
                nullable=column.nullable,
                server_default=column.server_default,
            )
        op.add_column(table_name, column)


def _ensure_index(table_name, index_name, columns):
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table(table_name):
        return
    indexes = {index["name"] for index in inspector.get_indexes(table_name)}
    if index_name not in indexes:
        op.create_index(index_name, table_name, columns)


def upgrade():
    _add_column("tenants", sa.Column("settings", sa.JSON(), nullable=True))
    _add_column("sensors", sa.Column("name", sa.String(length=255), nullable=True))
    _add_column(
        "sensors",
        sa.Column(
            "zone_id",
            sa.Integer(),
            sa.ForeignKey("zones.id"),
            nullable=True,
        ),
    )
    _ensure_index("sensors", "ix_sensors_zone_id", ["zone_id"])

    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("audit_logs"):
        audit_tenant_column = _column("audit_logs", "tenant_id")
        if audit_tenant_column is None:
            _add_column(
                "audit_logs",
                sa.Column(
                    "tenant_id",
                    sa.Integer(),
                    sa.ForeignKey("tenants.id"),
                    nullable=True,
                ),
            )
            connection = op.get_bind()
            if (
                inspector.has_table("sensors")
                and _column("audit_logs", "sensor_id") is not None
                and _column("sensors", "tenant_id") is not None
            ):
                connection.execute(
                    sa.text(
                        "UPDATE audit_logs SET tenant_id = "
                        "(SELECT tenant_id FROM sensors WHERE sensors.id = audit_logs.sensor_id) "
                        "WHERE tenant_id IS NULL AND sensor_id IS NOT NULL"
                    )
                )
            if inspector.has_table("tenants") and _column("tenants", "id") is not None:
                default_tenant_id = connection.execute(
                    sa.text("SELECT id FROM tenants ORDER BY id LIMIT 1")
                ).scalar_one_or_none()
                if default_tenant_id is not None:
                    connection.execute(
                        sa.text(
                            "UPDATE audit_logs SET tenant_id = :tenant_id "
                            "WHERE tenant_id IS NULL"
                        ),
                        {"tenant_id": default_tenant_id},
                    )
    _ensure_index("audit_logs", "ix_audit_logs_tenant_id", ["tenant_id"])

    sensor_id_column = _column("audit_logs", "sensor_id")
    if sensor_id_column is not None and not sensor_id_column["nullable"]:
        with op.batch_alter_table("audit_logs") as batch_op:
            batch_op.alter_column(
                "sensor_id",
                existing_type=sa.Integer(),
                nullable=True,
            )

    for column in (
        sa.Column("coordinates", sa.Text(), nullable=True),
        sa.Column("asset_ratio", sa.String(), nullable=True, server_default="1:1"),
        sa.Column("position_ratio", sa.String(), nullable=True, server_default="50:50"),
        sa.Column("target_metrics", sa.Text(), nullable=True),
    ):
        _add_column("zones", column)

    _add_column(
        "telemetry_playback_sessions",
        sa.Column(
            "recurring",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    _add_column(
        "telemetry_playback_sessions",
        sa.Column("schedule_cron", sa.String(length=200), nullable=True),
    )


def downgrade():
    for table_name, index_name in (
        ("audit_logs", "ix_audit_logs_tenant_id"),
        ("sensors", "ix_sensors_zone_id"),
    ):
        inspector = sa.inspect(op.get_bind())
        if inspector.has_table(table_name):
            indexes = {index["name"] for index in inspector.get_indexes(table_name)}
            if index_name in indexes:
                op.drop_index(index_name, table_name=table_name)

    sensor_id_column = _column("audit_logs", "sensor_id")
    if sensor_id_column is not None and sensor_id_column["nullable"]:
        null_sensor_count = op.get_bind().execute(
            sa.text("SELECT COUNT(*) FROM audit_logs WHERE sensor_id IS NULL")
        ).scalar_one()
        if null_sensor_count:
            raise RuntimeError(
                "Cannot restore non-null audit sensor_id while sensorless audit rows exist"
            )
        with op.batch_alter_table("audit_logs") as batch_op:
            batch_op.alter_column(
                "sensor_id",
                existing_type=sa.Integer(),
                nullable=False,
            )

    for table_name, column_name in (
        ("telemetry_playback_sessions", "schedule_cron"),
        ("telemetry_playback_sessions", "recurring"),
        ("zones", "target_metrics"),
        ("zones", "position_ratio"),
        ("zones", "asset_ratio"),
        ("zones", "coordinates"),
        ("audit_logs", "tenant_id"),
        ("sensors", "zone_id"),
        ("sensors", "name"),
        ("tenants", "settings"),
    ):
        if _column(table_name, column_name) is not None:
            op.drop_column(table_name, column_name)
