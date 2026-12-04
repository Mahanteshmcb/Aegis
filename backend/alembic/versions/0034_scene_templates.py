"""Persist tenant-owned scene device and zone templates."""
from alembic import op
import sqlalchemy as sa


revision = "0034_scene_templates"
down_revision = "0033_production_schema_parity"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("scene_templates"):
        op.create_table(
            "scene_templates",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
            sa.Column("template_type", sa.String(length=16), nullable=False),
            sa.Column("name", sa.String(length=128), nullable=False),
            sa.Column("category", sa.String(length=64), nullable=False),
            sa.Column("config", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("tenant_id", "template_type", "name", name="uq_scene_templates_tenant_type_name"),
        )

    indexes = {index["name"] for index in sa.inspect(op.get_bind()).get_indexes("scene_templates")}
    if "ix_scene_templates_tenant_id" not in indexes:
        op.create_index("ix_scene_templates_tenant_id", "scene_templates", ["tenant_id"])


def downgrade():
    op.drop_index("ix_scene_templates_tenant_id", table_name="scene_templates")
    op.drop_table("scene_templates")
