"""Persist versioned, explainable safety-rule configuration."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "0021_safety_rule_governance"
down_revision = "0020_device_scene_models"
branch_labels = None
depends_on = None

_CREATED_TABLES = "_aegis_0021_created_tables"

def _governance_columns():
    return (
        sa.Column("source", sa.String(length=32), nullable=False, server_default="sensor"),
        sa.Column("aggregation", sa.String(length=16), nullable=False, server_default="latest"),
        sa.Column("window_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("hysteresis", sa.Float(), nullable=False, server_default="0"),
        sa.Column("action_type", sa.String(length=32), nullable=False, server_default="block"),
        sa.Column(
            "owner_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", name="fk_safety_rules_owner_user_id_users"),
            nullable=True,
        ),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("cooldown_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("effective_at", sa.DateTime(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
    )


def _safety_event_columns():
    return (
        sa.Column("rule_version", sa.Integer(), nullable=True),
        sa.Column("input_reference", sa.String(length=128), nullable=True),
        sa.Column("decision", sa.String(length=16), nullable=True),
        sa.Column("idempotency_key", sa.String(length=64), nullable=True),
    )


def _record_created_table(table_name):
    op.get_bind().execute(
        sa.text(
            f"INSERT INTO {_CREATED_TABLES} (table_name) VALUES (:table_name)"
        ),
        {"table_name": table_name},
    )


def upgrade():
    op.create_table(
        _CREATED_TABLES,
        sa.Column("table_name", sa.String(length=64), primary_key=True),
    )
    inspector = inspect(op.get_bind())
    if not inspector.has_table("safety_rules"):
        _record_created_table("safety_rules")
        governance_columns = _governance_columns()
        op.create_table(
            "safety_rules",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
            sa.Column("name", sa.String(length=200), nullable=False),
            sa.Column("sensor_type", sa.String(length=100), nullable=False),
            sa.Column("metric", sa.String(length=100), nullable=False),
            sa.Column("operator", sa.String(length=10), nullable=False),
            sa.Column("threshold", sa.Float(), nullable=False),
            sa.Column("severity", sa.String(length=50), nullable=True, server_default="warning"),
            sa.Column("enabled", sa.Boolean(), nullable=True, server_default=sa.true()),
            *governance_columns,
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_safety_rules_tenant_id", "safety_rules", ["tenant_id"])
    else:
        present = {column["name"] for column in inspector.get_columns("safety_rules")}
        missing_columns = [
            column for column in _governance_columns() if column.name not in present
        ]
        if missing_columns:
            with op.batch_alter_table("safety_rules") as batch_op:
                for column in missing_columns:
                    batch_op.add_column(column)

    inspector = inspect(op.get_bind())
    if not inspector.has_table("safety_events"):
        _record_created_table("safety_events")
        op.create_table(
            "safety_events",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
            sa.Column("rule_id", sa.Integer(), sa.ForeignKey("safety_rules.id"), nullable=True),
            sa.Column("message", sa.Text(), nullable=False),
            sa.Column("severity", sa.String(length=50), nullable=True, server_default="warning"),
            *_safety_event_columns(),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint(
                "idempotency_key",
                name="uq_safety_events_idempotency_key",
            ),
        )
        op.create_index("ix_safety_events_tenant_id", "safety_events", ["tenant_id"])
    else:
        present = {column["name"] for column in inspector.get_columns("safety_events")}
        missing_columns = [
            column for column in _safety_event_columns() if column.name not in present
        ]
        if missing_columns:
            with op.batch_alter_table("safety_events") as batch_op:
                for column in missing_columns:
                    batch_op.add_column(column)

        inspector = inspect(op.get_bind())
        unique_constraints = {
            constraint.get("name")
            for constraint in inspector.get_unique_constraints("safety_events")
        }
        indexes = {index["name"] for index in inspector.get_indexes("safety_events")}
        if (
            "idempotency_key" in {column.name for column in _safety_event_columns()}
            and "uq_safety_events_idempotency_key" not in unique_constraints
            and "uq_safety_events_idempotency_key" not in indexes
        ):
            op.create_index(
                "uq_safety_events_idempotency_key",
                "safety_events",
                ["idempotency_key"],
                unique=True,
            )


def downgrade():
    inspector = inspect(op.get_bind())
    created = set()
    if inspector.has_table(_CREATED_TABLES):
        created = {
            row[0]
            for row in op.get_bind().execute(
                sa.text(f"SELECT table_name FROM {_CREATED_TABLES}")
            )
        }

    for table_name in ("safety_events", "safety_rules"):
        if table_name in created and inspect(op.get_bind()).has_table(table_name):
            op.drop_table(table_name)

    inspector = inspect(op.get_bind())
    if inspector.has_table("safety_rules") and "safety_rules" not in created:
        present = {column["name"] for column in inspector.get_columns("safety_rules")}
        removable_columns = [
            column.name for column in _governance_columns() if column.name in present
        ]
        if removable_columns:
            with op.batch_alter_table("safety_rules") as batch_op:
                for column_name in reversed(removable_columns):
                    batch_op.drop_column(column_name)

    inspector = inspect(op.get_bind())
    if inspector.has_table("safety_events") and "safety_events" not in created:
        constraints = {
            constraint.get("name")
            for constraint in inspector.get_unique_constraints("safety_events")
        }
        indexes = {index["name"] for index in inspector.get_indexes("safety_events")}
        if "uq_safety_events_idempotency_key" in indexes:
            op.drop_index("uq_safety_events_idempotency_key", table_name="safety_events")
        elif "uq_safety_events_idempotency_key" in constraints:
            with op.batch_alter_table("safety_events") as batch_op:
                batch_op.drop_constraint(
                    "uq_safety_events_idempotency_key",
                    type_="unique",
                )
        present = {column["name"] for column in inspect(op.get_bind()).get_columns("safety_events")}
        removable_columns = [
            column.name for column in _safety_event_columns() if column.name in present
        ]
        if removable_columns:
            with op.batch_alter_table("safety_events") as batch_op:
                for column_name in reversed(removable_columns):
                    batch_op.drop_column(column_name)

    if inspect(op.get_bind()).has_table(_CREATED_TABLES):
        op.drop_table(_CREATED_TABLES)
