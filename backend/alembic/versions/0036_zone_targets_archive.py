"""Add zone archive state and operating target history."""

from alembic import op
import sqlalchemy as sa


revision = "0036_zone_targets_archive"
down_revision = "0035_alert_workflow"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("zones"):
        if not inspector.has_table("zone_operating_targets"):
            return
        return
    zone_columns = {column["name"] for column in inspector.get_columns("zones")}
    if "archived_at" not in zone_columns:
        op.add_column("zones", sa.Column("archived_at", sa.DateTime(), nullable=True))

    if not inspector.has_table("zone_operating_targets"):
        op.create_table(
            "zone_operating_targets",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
            sa.Column("zone_id", sa.Integer(), sa.ForeignKey("zones.id", ondelete="CASCADE"), nullable=False),
            sa.Column("crop_type", sa.String(length=100), nullable=False),
            sa.Column("crop_stage", sa.String(length=100), nullable=False),
            sa.Column("units", sa.JSON(), nullable=False),
            sa.Column("targets", sa.JSON(), nullable=False),
            sa.Column("valid_ranges", sa.JSON(), nullable=False),
            sa.Column("effective_at", sa.DateTime(), nullable=False),
            sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_zone_operating_targets_tenant_id", "zone_operating_targets", ["tenant_id"])
        op.create_index("ix_zone_operating_targets_zone_id", "zone_operating_targets", ["zone_id"])


def downgrade():
    op.drop_index("ix_zone_operating_targets_zone_id", table_name="zone_operating_targets")
    op.drop_index("ix_zone_operating_targets_tenant_id", table_name="zone_operating_targets")
    op.drop_table("zone_operating_targets")
    with op.batch_alter_table("zones") as batch_op:
        batch_op.drop_column("archived_at")
