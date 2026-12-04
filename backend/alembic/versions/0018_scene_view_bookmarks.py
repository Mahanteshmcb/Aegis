"""Persist user-owned digital-twin scene views."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "0018_scene_view_bookmarks"
down_revision = "0017_device_position_provenance"
branch_labels = None
depends_on = None


TABLE_NAME = "scene_view_bookmarks"


def upgrade():
    if inspect(op.get_bind()).has_table(TABLE_NAME):
        return
    op.create_table(
        TABLE_NAME,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("view_state", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("tenant_id", "user_id", "name", name="uq_scene_view_bookmarks_owner_name"),
    )
    op.create_index("ix_scene_view_bookmarks_tenant_id", TABLE_NAME, ["tenant_id"])
    op.create_index("ix_scene_view_bookmarks_user_id", TABLE_NAME, ["user_id"])


def downgrade():
    if not inspect(op.get_bind()).has_table(TABLE_NAME):
        return
    op.drop_index("ix_scene_view_bookmarks_user_id", table_name=TABLE_NAME)
    op.drop_index("ix_scene_view_bookmarks_tenant_id", table_name=TABLE_NAME)
    op.drop_table(TABLE_NAME)
