"""Align legacy zone foreign keys with the canonical zones.id key."""
from alembic import op
import sqlalchemy as sa


revision = "0030_zone_foreign_key_alignment"
down_revision = "0029_legacy_schema_parity"
branch_labels = None
depends_on = None


_SQLITE_FK_NAMING = {
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"
}


def _zone_foreign_key(table_name):
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table(table_name):
        return None
    return next(
        (
            foreign_key
            for foreign_key in inspector.get_foreign_keys(table_name)
            if foreign_key["constrained_columns"] == ["zone_id"]
            and foreign_key["referred_table"] == "zones"
        ),
        None,
    )


def _has_orphaned_zone_ids(table_name):
    return (
        op.get_bind()
        .execute(
            sa.text(
                f"SELECT 1 FROM {table_name} AS child "
                "LEFT JOIN zones AS parent ON parent.id = child.zone_id "
                "WHERE child.zone_id IS NOT NULL AND parent.id IS NULL LIMIT 1"
            )
        )
        .first()
        is not None
    )


def _align_zone_foreign_key(table_name):
    foreign_key = _zone_foreign_key(table_name)
    if foreign_key is None or foreign_key["referred_columns"] == ["id"]:
        return
    if _has_orphaned_zone_ids(table_name):
        raise RuntimeError(
            f"Cannot align {table_name}.zone_id: rows reference missing zones.id values"
        )

    connection = op.get_bind()
    if connection.dialect.name == "sqlite":
        constraint_name = foreign_key["name"] or (
            f"fk_{table_name}_zone_id_zones"
        )
        with op.batch_alter_table(
            table_name,
            naming_convention=_SQLITE_FK_NAMING,
        ) as batch_op:
            batch_op.drop_constraint(constraint_name, type_="foreignkey")
            batch_op.create_foreign_key(
                f"fk_{table_name}_zone_id_zones_id",
                "zones",
                ["zone_id"],
                ["id"],
            )
        return

    constraint_name = foreign_key["name"]
    if constraint_name is None:
        raise RuntimeError(
            f"Cannot align unnamed {table_name}.zone_id foreign key on "
            f"{connection.dialect.name}"
        )
    op.drop_constraint(constraint_name, table_name, type_="foreignkey")
    op.create_foreign_key(
        f"fk_{table_name}_zone_id_zones_id",
        table_name,
        "zones",
        ["zone_id"],
        ["id"],
    )


def upgrade():
    for table_name in ("digital_twin_devices", "irrigation_systems"):
        _align_zone_foreign_key(table_name)


def downgrade():
    # Recreating the legacy zones.zone_id target would make zone writes invalid.
    pass
