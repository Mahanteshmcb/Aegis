"""Scene entity models for Day 73 digital twin scene objects."""
from datetime import datetime
from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy import JSON as SAJSON

from backend.database import Base


class SceneEntity(Base):
    __tablename__ = "scene_entities"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, nullable=True, index=True)
    name = Column(String(128), nullable=False)
    type = Column(String(64), nullable=True)
    model = Column(String(128), nullable=True)
    x = Column(Float, default=0.0)
    y = Column(Float, default=0.0)
    z = Column(Float, default=0.0)
    rotation = Column(Float, default=0.0)
    state = Column(SAJSON, default={})
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class SceneViewBookmark(Base):
    __tablename__ = "scene_view_bookmarks"
    __table_args__ = (
        UniqueConstraint("tenant_id", "user_id", "name", name="uq_scene_view_bookmarks_owner_name"),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(80), nullable=False)
    view_state = Column(SAJSON, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class SceneTemplate(Base):
    __tablename__ = "scene_templates"
    __table_args__ = (
        UniqueConstraint("tenant_id", "template_type", "name", name="uq_scene_templates_tenant_type_name"),
    )

    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    template_type = Column(String(16), nullable=False)
    name = Column(String(128), nullable=False)
    category = Column(String(64), nullable=False)
    config = Column(SAJSON, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
