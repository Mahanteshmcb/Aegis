"""
Safety models: SafetyRule, SafetyEvent, EmergencyStop
"""
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from datetime import datetime
from backend.database import Base


class RecommendationFeedback(Base):
    __tablename__ = "recommendation_feedback"
    __table_args__ = (
        CheckConstraint(
            "action IN ('accept', 'reject', 'defer')",
            name="ck_recommendation_feedback_action",
        ),
        Index(
            "ix_recommendation_feedback_tenant_actor_created",
            "tenant_id",
            "actor_user_id",
            "created_at",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False, index=True)
    actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    actor_email = Column(String(255), nullable=False)
    recommendation_id = Column(String(64), nullable=False, index=True)
    action = Column(String(16), nullable=False)
    reason = Column(Text, nullable=True)
    consent_to_evaluation = Column(Boolean, nullable=False, default=False)
    evidence_references = Column(JSON, nullable=False, default=list)
    recommendation_snapshot = Column(JSON, nullable=True)
    correction_of_id = Column(Integer, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    retention_until = Column(DateTime, nullable=False, index=True)


class SafetyRule(Base):
    __tablename__ = "safety_rules"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    name = Column(String(200), nullable=False)
    sensor_type = Column(String(100), nullable=False)
    metric = Column(String(100), nullable=False)  # e.g., "co2.ppm" or "temperature"
    operator = Column(String(10), nullable=False)  # 'lt' or 'gt'
    threshold = Column(Float, nullable=False)
    severity = Column(String(50), default="warning")
    enabled = Column(Boolean, default=True)
    source = Column(String(32), nullable=False, default="sensor")
    aggregation = Column(String(16), nullable=False, default="latest")
    window_seconds = Column(Integer, nullable=False, default=0)
    hysteresis = Column(Float, nullable=False, default=0.0)
    action_type = Column(String(32), nullable=False, default="block")
    owner_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    version = Column(Integer, nullable=False, default=1)
    cooldown_seconds = Column(Integer, nullable=False, default=0)
    effective_at = Column(DateTime, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class SafetyEvent(Base):
    __tablename__ = "safety_events"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_safety_events_idempotency_key"),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    rule_id = Column(Integer, ForeignKey("safety_rules.id"), nullable=True)
    message = Column(Text, nullable=False)
    severity = Column(String(50), default="warning")
    rule_version = Column(Integer, nullable=True)
    input_reference = Column(String(128), nullable=True)
    decision = Column(String(16), nullable=True)
    idempotency_key = Column(String(64), nullable=True, unique=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    rule = relationship("SafetyRule")


class EmergencyStop(Base):
    __tablename__ = "emergency_stop"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    active = Column(Boolean, default=False)
    reason = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class PerimeterLockdown(Base):
    __tablename__ = "perimeter_lockdown"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    active = Column(Boolean, default=False)
    reason = Column(String(255), nullable=True)
    initiated_by = Column(String(120), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class AccessControlEvent(Base):
    __tablename__ = "access_control_events"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    user_name = Column(String(200), nullable=True)
    method = Column(String(100), nullable=False)
    status = Column(String(50), nullable=False)
    location = Column(String(200), nullable=True)
    message = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class SecurityPatrol(Base):
    __tablename__ = "security_patrols"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    active = Column(Boolean, default=False)
    route_name = Column(String(200), nullable=True)
    assigned_robot = Column(String(100), nullable=True)
    status = Column(String(50), default="idle")
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class EvacuationProtocol(Base):
    __tablename__ = "evacuation_protocols"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    active = Column(Boolean, default=False)
    initiated_by = Column(String(120), nullable=True)
    incident_type = Column(String(120), nullable=True)
    affected_zones = Column(String(500), nullable=True)
    stage = Column(String(120), default="standby")
    instructions = Column(Text, nullable=True)
    reason = Column(String(255), nullable=True)
    started_at = Column(DateTime, nullable=True)
    ended_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
