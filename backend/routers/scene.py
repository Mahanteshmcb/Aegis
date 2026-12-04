"""Router for scene entity CRUD endpoints (Day 73 starter)."""
import math
from datetime import datetime
from typing import Any, Dict, List, Literal
from fastapi import APIRouter, HTTPException, Depends, status
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy.exc import IntegrityError

from sqlalchemy.orm import Session

from backend.dependencies import get_current_user, get_db, has_permission, require_permission
from backend.audit_utils import record_actor_audit_event
from backend.blockchain_connector import get_blockchain_connector
from backend import models_scene as models
from backend.services import scene as scene_service

router = APIRouter(prefix="/api/v1/scene", tags=["scene"])


class SceneEntityIn(BaseModel):
    name: str
    type: str | None = None
    model: str | None = None
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    rotation: float = 0.0
    state: dict | None = None


class SceneEntityOut(SceneEntityIn):
    id: int


class SceneViewState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    camera_preset: Literal[
        "home", "top", "bottom", "front", "back", "side", "left", "isometric",
        "geographic", "estate-overview", "building-exterior", "asset-inspector",
    ] = "home"
    camera_orbit: Dict[str, float] = Field(default_factory=lambda: {"azimuth": 0.0, "elevation": 0.0})
    zoom_level: float = Field(default=1, ge=0.55, le=2.2)
    interaction_mode: Literal["select", "pan", "orbit"] = "orbit"
    label_density: Literal["selected", "all"] = "selected"
    layers: Dict[str, bool] = Field(default_factory=dict)
    filters: Dict[str, str] = Field(default_factory=dict)

    @field_validator("layers")
    @classmethod
    def validate_layers(cls, value):
        allowed = {
            "zones", "labels", "robots", "sensors", "actuators", "connections",
            "grid", "alerts", "telemetry", "source", "trails", "coverage", "routes",
        }
        if not set(value).issubset(allowed):
            raise ValueError("layers contains an unsupported scene layer")
        return value

    @field_validator("camera_orbit")
    @classmethod
    def validate_camera_orbit(cls, value):
        if set(value) != {"azimuth", "elevation"} or any(
            not math.isfinite(angle) or abs(angle) > 10_000 for angle in value.values()
        ):
            raise ValueError("camera_orbit must contain finite azimuth and elevation angles")
        return value

    @field_validator("filters")
    @classmethod
    def validate_filters(cls, value):
        allowed = {"zoneId", "type", "status", "connectivity", "adapter", "controlMode", "spatial", "alerts"}
        if not set(value).issubset(allowed) or any(len(item) > 100 for item in value.values()):
            raise ValueError("filters contains an unsupported key or value")
        return value


class SceneBookmarkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    view_state: SceneViewState

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Bookmark name cannot be blank")
        return value


class SceneBookmarkOut(BaseModel):
    id: int
    name: str
    view_state: SceneViewState
    updated_at: datetime


class SceneTemplateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    template_type: Literal["device", "zone"]
    name: str = Field(min_length=1, max_length=128)
    category: str = Field(min_length=1, max_length=64)
    config: Dict[str, Any]

    @field_validator("name", "category")
    @classmethod
    def normalize_label(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Template name and category cannot be blank")
        return value

    @model_validator(mode="after")
    def validate_config(self):
        if self.template_type == "device":
            allowed = {"kind", "device_type", "adapter_type", "scene_model"}
            if self.config.get("kind") not in {"sensor", "robot", "actuator"}:
                raise ValueError("Device template kind must be sensor, robot, or actuator")
            for key in ("device_type", "adapter_type", "scene_model"):
                value = self.config.get(key)
                if value is not None and (not isinstance(value, str) or not value.strip() or len(value) > 100):
                    raise ValueError(f"{key} must be a non-empty string of at most 100 characters")
        else:
            allowed = {
                "description", "location", "width", "height", "depth",
                "spatial_status", "coordinate_system",
            }
            if self.config.get("spatial_status", "inferred") not in {"inferred", "surveyed"}:
                raise ValueError("Zone template spatial_status must be inferred or surveyed")
            for key in ("width", "height", "depth"):
                value = self.config.get(key)
                if value is not None and (
                    not isinstance(value, (int, float))
                    or isinstance(value, bool)
                    or not math.isfinite(value)
                    or value <= 0
                    or value > 10_000
                ):
                    raise ValueError(f"{key} must be a finite positive dimension no greater than 10000")
            string_limits = {"description": 500, "location": 255, "coordinate_system": 255}
            for key, limit in string_limits.items():
                value = self.config.get(key)
                if value is not None and (not isinstance(value, str) or len(value) > limit):
                    raise ValueError(f"{key} must be a string of at most {limit} characters")
        if not set(self.config).issubset(allowed):
            raise ValueError("Template config contains an unsupported field")
        return self


class SceneTemplateOut(BaseModel):
    id: int
    template_type: Literal["device", "zone"]
    name: str
    category: str
    config: Dict[str, Any]
    updated_at: datetime


def _template_permission(template_type: str) -> str:
    return "devices.manage" if template_type == "device" else "zones.manage"


def _require_template_permission(current_user, template_type: str):
    if not has_permission(current_user, _template_permission(template_type)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission denied")


def _template_output(template):
    return SceneTemplateOut(
        id=template.id,
        template_type=template.template_type,
        name=template.name,
        category=template.category,
        config=template.config,
        updated_at=template.updated_at,
    )


@router.get("/templates", response_model=List[SceneTemplateOut])
def list_templates(
    template_type: Literal["device", "zone"] | None = None,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    tenant_id, _ = _bookmark_owner(current_user)
    query = db.query(models.SceneTemplate).filter(models.SceneTemplate.tenant_id == tenant_id)
    if template_type:
        query = query.filter(models.SceneTemplate.template_type == template_type)
    return [_template_output(row) for row in query.order_by(models.SceneTemplate.template_type, models.SceneTemplate.category, models.SceneTemplate.name).all()]


@router.post("/templates", response_model=SceneTemplateOut, status_code=status.HTTP_201_CREATED)
def create_template(
    payload: SceneTemplateIn,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    _require_template_permission(current_user, payload.template_type)
    tenant_id, _ = _bookmark_owner(current_user)
    template = models.SceneTemplate(
        tenant_id=tenant_id,
        template_type=payload.template_type,
        name=payload.name,
        category=payload.category,
        config=payload.config,
    )
    db.add(template)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A template with this name already exists") from exc
    db.refresh(template)
    return _template_output(template)


@router.put("/templates/{template_id}", response_model=SceneTemplateOut)
def update_template(
    template_id: int,
    payload: SceneTemplateIn,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    _require_template_permission(current_user, payload.template_type)
    tenant_id, _ = _bookmark_owner(current_user)
    template = db.query(models.SceneTemplate).filter(
        models.SceneTemplate.id == template_id,
        models.SceneTemplate.tenant_id == tenant_id,
        models.SceneTemplate.template_type == payload.template_type,
    ).first()
    if template is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scene template not found")
    template.name = payload.name
    template.category = payload.category
    template.config = payload.config
    template.updated_at = datetime.utcnow()
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A template with this name already exists") from exc
    db.refresh(template)
    return _template_output(template)


@router.delete("/templates/{template_id}")
def delete_template(
    template_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    tenant_id, _ = _bookmark_owner(current_user)
    template = db.query(models.SceneTemplate).filter(
        models.SceneTemplate.id == template_id,
        models.SceneTemplate.tenant_id == tenant_id,
    ).first()
    if template is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scene template not found")
    _require_template_permission(current_user, template.template_type)
    db.delete(template)
    db.commit()
    return {"deleted": True, "id": template_id}


def _bookmark_owner(current_user):
    get_value = current_user.get if isinstance(current_user, dict) else lambda key, default=None: getattr(current_user, key, default)
    tenant_id = get_value("tenant_id")
    user_id = get_value("id")
    if tenant_id is None or user_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authenticated user identity is unavailable")
    return int(tenant_id), int(user_id)


def _bookmark_output(bookmark):
    return SceneBookmarkOut(
        id=bookmark.id,
        name=bookmark.name,
        view_state=bookmark.view_state,
        updated_at=bookmark.updated_at,
    )


@router.get("/bookmarks", response_model=List[SceneBookmarkOut])
def list_bookmarks(db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    tenant_id, user_id = _bookmark_owner(current_user)
    bookmarks = db.query(models.SceneViewBookmark).filter(
        models.SceneViewBookmark.tenant_id == tenant_id,
        models.SceneViewBookmark.user_id == user_id,
    ).order_by(models.SceneViewBookmark.name, models.SceneViewBookmark.id).all()
    return [_bookmark_output(bookmark) for bookmark in bookmarks]


@router.post("/bookmarks", response_model=SceneBookmarkOut, status_code=status.HTTP_201_CREATED)
def create_bookmark(payload: SceneBookmarkIn, db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    tenant_id, user_id = _bookmark_owner(current_user)
    bookmark = models.SceneViewBookmark(
        tenant_id=tenant_id,
        user_id=user_id,
        name=payload.name,
        view_state=payload.view_state.model_dump(),
    )
    db.add(bookmark)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A bookmark with this name already exists") from exc
    db.refresh(bookmark)
    return _bookmark_output(bookmark)


@router.put("/bookmarks/{bookmark_id}", response_model=SceneBookmarkOut)
def update_bookmark(bookmark_id: int, payload: SceneBookmarkIn, db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    tenant_id, user_id = _bookmark_owner(current_user)
    bookmark = db.query(models.SceneViewBookmark).filter(
        models.SceneViewBookmark.id == bookmark_id,
        models.SceneViewBookmark.tenant_id == tenant_id,
        models.SceneViewBookmark.user_id == user_id,
    ).first()
    if bookmark is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scene bookmark not found")
    bookmark.name = payload.name
    bookmark.view_state = payload.view_state.model_dump()
    bookmark.updated_at = datetime.utcnow()
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A bookmark with this name already exists") from exc
    db.refresh(bookmark)
    return _bookmark_output(bookmark)


@router.delete("/bookmarks/{bookmark_id}")
def delete_bookmark(bookmark_id: int, db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    tenant_id, user_id = _bookmark_owner(current_user)
    bookmark = db.query(models.SceneViewBookmark).filter(
        models.SceneViewBookmark.id == bookmark_id,
        models.SceneViewBookmark.tenant_id == tenant_id,
        models.SceneViewBookmark.user_id == user_id,
    ).first()
    if bookmark is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scene bookmark not found")
    db.delete(bookmark)
    db.commit()
    return {"deleted": True, "id": bookmark_id}


def _record_scene_action(db: Session, actor, event_type: str, entity_id: int, details: dict):
    tenant_id = actor.tenant_id if hasattr(actor, "tenant_id") else actor["tenant_id"]
    return record_actor_audit_event(
        db, tenant_id, actor, event_type, "scene_entity", entity_id, details,
        blockchain=get_blockchain_connector(),
    )


@router.get("/entities", response_model=List[SceneEntityOut])
def list_entities(db=Depends(get_db), current_user=Depends(get_current_user)):
    tenant_id = current_user.tenant_id if hasattr(current_user, "tenant_id") else current_user["tenant_id"]
    rows = db.query(models.SceneEntity).filter(models.SceneEntity.tenant_id == tenant_id).all()
    return [
        SceneEntityOut(
            id=r.id,
            name=r.name,
            type=r.type,
            model=r.model,
            x=r.x,
            y=r.y,
            z=r.z,
            rotation=r.rotation,
            state=r.state or {},
        )
        for r in rows
    ]


@router.post("/entities", response_model=SceneEntityOut)
async def create_entity(
    schema: SceneEntityIn,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("devices.manage")),
):
    tenant_id = current_user.tenant_id if hasattr(current_user, "tenant_id") else current_user["tenant_id"]
    existing = db.query(models.SceneEntity).filter(
        models.SceneEntity.name == schema.name,
        models.SceneEntity.tenant_id == tenant_id,
    ).first()
    if existing:
        existing.type = schema.type
        existing.model = schema.model
        existing.x = schema.x
        existing.y = schema.y
        existing.z = schema.z
        existing.rotation = schema.rotation
        existing.state = schema.state or {}
        db.add(existing)
        db.flush()
        _record_scene_action(
            db, current_user, "scene_entity_updated", existing.id,
            {"name": existing.name, "type": existing.type, "model": existing.model,
             "position": {"x": existing.x, "y": existing.y, "z": existing.z},
             "rotation": existing.rotation, "state": existing.state or {}},
        )
        db.refresh(existing)
        ent = existing
    else:
        ent = models.SceneEntity(
            name=schema.name,
            type=schema.type,
            model=schema.model,
            x=schema.x,
            y=schema.y,
            z=schema.z,
            rotation=schema.rotation,
            state=schema.state or {},
            tenant_id=tenant_id,
        )
        db.add(ent)
        db.flush()
        _record_scene_action(
            db, current_user, "scene_entity_created", ent.id,
            {"name": ent.name, "type": ent.type, "model": ent.model,
             "position": {"x": ent.x, "y": ent.y, "z": ent.z},
             "rotation": ent.rotation, "state": ent.state or {}},
        )
        db.refresh(ent)
    # Broadcast to realtime clients (best-effort)
    try:
        await scene_service.broadcast_entity_update({
            "id": ent.id,
            "name": ent.name,
            "type": ent.type,
            "model": ent.model,
            "x": ent.x,
            "y": ent.y,
            "z": ent.z,
            "rotation": ent.rotation,
            "state": ent.state or {},
        }, tenant_id)
    except Exception:
        pass
    return SceneEntityOut(
        id=ent.id,
        name=ent.name,
        type=ent.type,
        model=ent.model,
        x=ent.x,
        y=ent.y,
        z=ent.z,
        rotation=ent.rotation,
        state=ent.state or {},
    )


@router.put("/entities/{entity_id}", response_model=SceneEntityOut)
async def update_entity(
    entity_id: int,
    schema: SceneEntityIn,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("devices.manage")),
):
    tenant_id = current_user.tenant_id if hasattr(current_user, "tenant_id") else current_user["tenant_id"]
    ent = db.query(models.SceneEntity).filter(
        models.SceneEntity.id == entity_id, models.SceneEntity.tenant_id == tenant_id
    ).first()
    if not ent:
        raise HTTPException(status_code=404, detail="Entity not found")
    ent.name = schema.name
    ent.type = schema.type
    ent.model = schema.model
    ent.x = schema.x
    ent.y = schema.y
    ent.z = schema.z
    ent.rotation = schema.rotation
    ent.state = schema.state or {}
    db.add(ent)
    db.flush()
    _record_scene_action(
        db, current_user, "scene_entity_updated", ent.id,
        {"name": ent.name, "type": ent.type, "model": ent.model,
         "position": {"x": ent.x, "y": ent.y, "z": ent.z},
         "rotation": ent.rotation, "state": ent.state or {}},
    )
    db.refresh(ent)
    try:
        await scene_service.broadcast_entity_update({
            "id": ent.id,
            "name": ent.name,
            "type": ent.type,
            "model": ent.model,
            "x": ent.x,
            "y": ent.y,
            "z": ent.z,
            "rotation": ent.rotation,
            "state": ent.state or {},
        }, tenant_id)
    except Exception:
        pass
    return SceneEntityOut(
        id=ent.id,
        name=ent.name,
        type=ent.type,
        model=ent.model,
        x=ent.x,
        y=ent.y,
        z=ent.z,
        rotation=ent.rotation,
        state=ent.state or {},
    )


@router.delete("/entities/{entity_id}")
async def delete_entity(
    entity_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_permission("devices.manage")),
):
    tenant_id = current_user.tenant_id if hasattr(current_user, "tenant_id") else current_user["tenant_id"]
    ent = db.query(models.SceneEntity).filter(
        models.SceneEntity.id == entity_id, models.SceneEntity.tenant_id == tenant_id
    ).first()
    if not ent:
        raise HTTPException(status_code=404, detail="Entity not found")
    details = {
        "name": ent.name, "type": ent.type, "model": ent.model,
        "position": {"x": ent.x, "y": ent.y, "z": ent.z},
    }
    db.delete(ent)
    _record_scene_action(db, current_user, "scene_entity_deleted", entity_id, details)
    try:
        await scene_service.broadcast_entity_update({"id": entity_id, "deleted": True}, tenant_id)
    except Exception:
        pass
    return {"deleted": True}
