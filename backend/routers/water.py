"""
Water management API - collection, purification, irrigation, quality monitoring, and recycling.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from typing import Optional, List
from sqlalchemy.orm import Session
from datetime import datetime

from backend.dependencies import get_db, get_current_user
from backend.audit_utils import record_actor_audit_event
from backend.blockchain_connector import get_blockchain_connector
from backend.models.water import (
    WaterCollectionSystem,
    WaterPurificationUnit,
    IrrigationSystem,
    WaterQualityReading,
    WaterRecyclingLoop,
)
from backend.models.zones import Zone
from backend.services.domain_simulation import advance_water_simulation

router = APIRouter(prefix="/api/v1/water", tags=["water"])


def _record_water_action(db, actor, event_type, entity_type, entity_id, details):
    return record_actor_audit_event(
        db,
        actor["tenant_id"],
        actor,
        event_type,
        entity_type,
        entity_id,
        details,
        blockchain=get_blockchain_connector(),
    )


class SimulationAdvanceRequest(BaseModel):
    step_hours: float = Field(default=24.0, gt=0, le=720)


# --- SCHEMAS ---

class WaterCollectionSystemRequest(BaseModel):
    system_name: str
    collection_type: str
    capacity_liters: float = Field(gt=0)
    location: Optional[str] = None
    current_volume_liters: float = Field(default=0, ge=0)
    active: bool = True


class WaterCollectionSystemResponse(BaseModel):
    id: int
    system_name: str
    collection_type: str
    capacity_liters: float
    current_volume_liters: float
    active: bool
    location: Optional[str]
    last_emptied: Optional[str]


class WaterCollectionSystemUpdate(BaseModel):
    system_name: Optional[str] = None
    collection_type: Optional[str] = None
    capacity_liters: Optional[float] = Field(default=None, gt=0)
    current_volume_liters: Optional[float] = Field(default=None, ge=0)
    active: Optional[bool] = None
    location: Optional[str] = None


class WaterPurificationUnitRequest(BaseModel):
    unit_name: str
    purification_type: str
    flow_rate_lpm: Optional[float] = None
    efficiency_percent: Optional[float] = 95.0
    status: str = "ready"
    input_volume_liters: float = Field(default=0, ge=0)
    output_volume_liters: float = Field(default=0, ge=0)
    maintenance_interval_days: int = Field(default=30, gt=0)


class WaterPurificationUnitResponse(BaseModel):
    id: int
    unit_name: str
    purification_type: str
    status: str
    flow_rate_lpm: Optional[float]
    efficiency_percent: float
    input_volume_liters: float
    output_volume_liters: float
    last_maintenance: Optional[str]
    maintenance_interval_days: int = 30


class WaterPurificationUnitUpdate(BaseModel):
    unit_name: Optional[str] = None
    purification_type: Optional[str] = None
    status: Optional[str] = None
    flow_rate_lpm: Optional[float] = Field(default=None, gt=0)
    efficiency_percent: Optional[float] = Field(default=None, ge=0, le=100)
    input_volume_liters: Optional[float] = Field(default=None, ge=0)
    output_volume_liters: Optional[float] = Field(default=None, ge=0)
    maintenance_interval_days: Optional[int] = Field(default=None, gt=0)


class IrrigationSystemRequest(BaseModel):
    system_name: str
    irrigation_type: str
    zone_id: Optional[int] = None
    scheduled_frequency_minutes: Optional[int] = None
    water_per_cycle_liters: Optional[float] = None
    soil_moisture_target_percent: Optional[float] = 60.0
    status: str = "idle"
    optimization_enabled: bool = True


class IrrigationSystemResponse(BaseModel):
    id: int
    system_name: str
    irrigation_type: str
    status: str
    scheduled_frequency_minutes: Optional[int]
    last_watering: Optional[str]
    next_scheduled_watering: Optional[str]
    water_per_cycle_liters: Optional[float]
    optimization_enabled: bool
    zone_id: Optional[int] = None
    soil_moisture_target_percent: float = 60.0


class IrrigationSystemUpdate(BaseModel):
    system_name: Optional[str] = None
    irrigation_type: Optional[str] = None
    zone_id: Optional[int] = None
    status: Optional[str] = None
    scheduled_frequency_minutes: Optional[int] = Field(default=None, gt=0)
    water_per_cycle_liters: Optional[float] = Field(default=None, ge=0)
    optimization_enabled: Optional[bool] = None
    soil_moisture_target_percent: Optional[float] = Field(default=None, ge=0, le=100)


class WaterQualityReadingRequest(BaseModel):
    reading_location: str
    ph_level: Optional[float] = None
    turbidity_ntu: Optional[float] = None
    total_dissolved_solids_ppm: Optional[float] = None
    chlorine_ppm: Optional[float] = None
    dissolved_oxygen_ppm: Optional[float] = None
    temperature_celsius: Optional[float] = None
    bacterial_count_cfu_ml: Optional[float] = None
    contamination_detected: Optional[bool] = False
    contamination_type: Optional[str] = None
    contaminant_level_ppm: Optional[float] = None


class WaterQualityReadingResponse(BaseModel):
    id: int
    reading_location: str
    ph_level: Optional[float]
    turbidity_ntu: Optional[float]
    total_dissolved_solids_ppm: Optional[float]
    chlorine_ppm: Optional[float]
    dissolved_oxygen_ppm: Optional[float]
    temperature_celsius: Optional[float]
    bacterial_count_cfu_ml: Optional[float]
    contamination_detected: bool
    contamination_type: Optional[str]
    overall_quality_status: str
    created_at: str


class WaterRecyclingLoopRequest(BaseModel):
    loop_name: str
    loop_type: str
    source_system: Optional[str] = None
    destination_system: Optional[str] = None
    active: bool = True
    daily_recycled_liters: float = Field(default=0, ge=0)
    total_recycled_liters: float = Field(default=0, ge=0)
    efficiency_percent: float = Field(default=85, ge=0, le=100)


class WaterRecyclingLoopResponse(BaseModel):
    id: int
    loop_name: str
    loop_type: str
    active: bool
    daily_recycled_liters: float
    total_recycled_liters: float
    efficiency_percent: float
    source_system: Optional[str] = None
    destination_system: Optional[str] = None


class WaterRecyclingLoopUpdate(BaseModel):
    loop_name: Optional[str] = None
    loop_type: Optional[str] = None
    source_system: Optional[str] = None
    destination_system: Optional[str] = None
    active: Optional[bool] = None
    daily_recycled_liters: Optional[float] = Field(default=None, ge=0)
    total_recycled_liters: Optional[float] = Field(default=None, ge=0)
    efficiency_percent: Optional[float] = Field(default=None, ge=0, le=100)


# --- ENDPOINTS ---


def _tenant_record(db: Session, model, record_id: int, tenant_id: int, label: str):
    record = (
        db.query(model)
        .filter(model.id == record_id, model.tenant_id == tenant_id)
        .first()
    )
    if not record:
        raise HTTPException(status_code=404, detail=f"{label} not found")
    return record


def _apply_updates(record, payload: BaseModel, nullable_fields: set[str] | None = None) -> dict:
    updates = payload.model_dump(exclude_unset=True)
    nullable_fields = nullable_fields or set()
    for field, value in updates.items():
        if value is None and field not in nullable_fields:
            raise HTTPException(status_code=422, detail=f"{field} cannot be null")
        setattr(record, field, value)
    return updates

@router.get("/collection", response_model=List[WaterCollectionSystemResponse])
def list_collection_systems(db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    systems = (
        db.query(WaterCollectionSystem)
        .filter(WaterCollectionSystem.tenant_id == current_user["tenant_id"])
        .all()
    )
    return [
        {
            "id": s.id,
            "system_name": s.system_name,
            "collection_type": s.collection_type,
            "capacity_liters": s.capacity_liters,
            "current_volume_liters": s.current_volume_liters,
            "active": s.active,
            "location": s.location,
            "last_emptied": s.last_emptied.isoformat() if s.last_emptied else None,
        }
        for s in systems
    ]


@router.post("/collection", response_model=WaterCollectionSystemResponse)
def create_collection_system(
    payload: WaterCollectionSystemRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    system = WaterCollectionSystem(
        tenant_id=current_user["tenant_id"],
        system_name=payload.system_name,
        collection_type=payload.collection_type,
        capacity_liters=payload.capacity_liters,
        current_volume_liters=payload.current_volume_liters,
        active=payload.active,
        location=payload.location,
    )
    if system.current_volume_liters > system.capacity_liters:
        raise HTTPException(status_code=422, detail="Current volume cannot exceed collection capacity")
    db.add(system)
    db.commit()
    db.refresh(system)
    _record_water_action(
        db, current_user, "water_collection_created", "water_collection_system", system.id,
        {"name": system.system_name, "collection_type": system.collection_type, "location": system.location},
    )
    return {
        "id": system.id,
        "system_name": system.system_name,
        "collection_type": system.collection_type,
        "capacity_liters": system.capacity_liters,
        "current_volume_liters": system.current_volume_liters,
        "active": system.active,
        "location": system.location,
        "last_emptied": None,
    }


@router.put("/collection/{system_id}", response_model=WaterCollectionSystemResponse)
def update_collection_system(
    system_id: int,
    payload: WaterCollectionSystemUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    system = _tenant_record(db, WaterCollectionSystem, system_id, current_user["tenant_id"], "Collection system")
    updates = payload.model_dump(exclude_unset=True)
    if any(value is None for field, value in updates.items() if field not in {"location"}):
        raise HTTPException(status_code=422, detail="Required collection system fields cannot be null")
    capacity = updates.get("capacity_liters", system.capacity_liters)
    current_volume = updates.get("current_volume_liters", system.current_volume_liters)
    if current_volume > capacity:
        raise HTTPException(status_code=422, detail="Current volume cannot exceed collection capacity")
    for field, value in updates.items():
        setattr(system, field, value)
    db.commit()
    db.refresh(system)
    _record_water_action(db, current_user, "water_collection_updated", "water_collection_system", system.id, updates)
    return {
        "id": system.id,
        "system_name": system.system_name,
        "collection_type": system.collection_type,
        "capacity_liters": system.capacity_liters,
        "current_volume_liters": system.current_volume_liters,
        "active": system.active,
        "location": system.location,
        "last_emptied": system.last_emptied.isoformat() if system.last_emptied else None,
    }


@router.delete("/collection/{system_id}")
def delete_collection_system(
    system_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    system = _tenant_record(db, WaterCollectionSystem, system_id, current_user["tenant_id"], "Collection system")
    details = {"name": system.system_name, "collection_type": system.collection_type}
    db.delete(system)
    db.commit()
    _record_water_action(db, current_user, "water_collection_deleted", "water_collection_system", system_id, details)
    return {"message": "Collection system deleted"}


@router.get("/purification", response_model=List[WaterPurificationUnitResponse])
def list_purification_units(db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    units = (
        db.query(WaterPurificationUnit)
        .filter(WaterPurificationUnit.tenant_id == current_user["tenant_id"])
        .all()
    )
    return [
        {
            "id": u.id,
            "unit_name": u.unit_name,
            "purification_type": u.purification_type,
            "status": u.status,
            "flow_rate_lpm": u.flow_rate_lpm,
            "efficiency_percent": u.efficiency_percent,
            "input_volume_liters": u.input_volume_liters,
            "output_volume_liters": u.output_volume_liters,
            "last_maintenance": u.last_maintenance.isoformat() if u.last_maintenance else None,
            "maintenance_interval_days": u.maintenance_interval_days,
        }
        for u in units
    ]


@router.post("/purification", response_model=WaterPurificationUnitResponse)
def create_purification_unit(
    payload: WaterPurificationUnitRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    unit = WaterPurificationUnit(
        tenant_id=current_user["tenant_id"],
        unit_name=payload.unit_name,
        purification_type=payload.purification_type,
        flow_rate_lpm=payload.flow_rate_lpm,
        efficiency_percent=payload.efficiency_percent,
        status=payload.status,
        input_volume_liters=payload.input_volume_liters,
        output_volume_liters=payload.output_volume_liters,
        maintenance_interval_days=payload.maintenance_interval_days,
    )
    db.add(unit)
    db.commit()
    db.refresh(unit)
    _record_water_action(
        db, current_user, "water_purification_unit_created", "water_purification_unit", unit.id,
        {"name": unit.unit_name, "purification_type": unit.purification_type},
    )
    return {
        "id": unit.id,
        "unit_name": unit.unit_name,
        "purification_type": unit.purification_type,
        "status": unit.status,
        "flow_rate_lpm": unit.flow_rate_lpm,
        "efficiency_percent": unit.efficiency_percent,
        "input_volume_liters": unit.input_volume_liters,
        "output_volume_liters": unit.output_volume_liters,
        "last_maintenance": None,
        "maintenance_interval_days": unit.maintenance_interval_days,
    }


@router.put("/purification/{unit_id}", response_model=WaterPurificationUnitResponse)
def update_purification_unit(
    unit_id: int,
    payload: WaterPurificationUnitUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    unit = _tenant_record(db, WaterPurificationUnit, unit_id, current_user["tenant_id"], "Purification unit")
    updates = _apply_updates(unit, payload, {"flow_rate_lpm"})
    db.commit()
    db.refresh(unit)
    _record_water_action(db, current_user, "water_purification_unit_updated", "water_purification_unit", unit.id, updates)
    return {
        "id": unit.id,
        "unit_name": unit.unit_name,
        "purification_type": unit.purification_type,
        "status": unit.status,
        "flow_rate_lpm": unit.flow_rate_lpm,
        "efficiency_percent": unit.efficiency_percent,
        "input_volume_liters": unit.input_volume_liters,
        "output_volume_liters": unit.output_volume_liters,
        "last_maintenance": unit.last_maintenance.isoformat() if unit.last_maintenance else None,
        "maintenance_interval_days": unit.maintenance_interval_days,
    }


@router.delete("/purification/{unit_id}")
def delete_purification_unit(
    unit_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    unit = _tenant_record(db, WaterPurificationUnit, unit_id, current_user["tenant_id"], "Purification unit")
    details = {"name": unit.unit_name, "purification_type": unit.purification_type}
    db.delete(unit)
    db.commit()
    _record_water_action(db, current_user, "water_purification_unit_deleted", "water_purification_unit", unit_id, details)
    return {"message": "Purification unit deleted"}


@router.get("/irrigation", response_model=List[IrrigationSystemResponse])
def list_irrigation_systems(db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    systems = (
        db.query(IrrigationSystem)
        .filter(IrrigationSystem.tenant_id == current_user["tenant_id"])
        .all()
    )
    return [
        {
            "id": s.id,
            "system_name": s.system_name,
            "irrigation_type": s.irrigation_type,
            "status": s.status,
            "scheduled_frequency_minutes": s.scheduled_frequency_minutes,
            "last_watering": s.last_watering.isoformat() if s.last_watering else None,
            "next_scheduled_watering": s.next_scheduled_watering.isoformat() if s.next_scheduled_watering else None,
            "water_per_cycle_liters": s.water_per_cycle_liters,
            "optimization_enabled": s.optimization_enabled,
            "zone_id": s.zone_id,
            "soil_moisture_target_percent": s.soil_moisture_target_percent,
        }
        for s in systems
    ]


@router.post("/irrigation", response_model=IrrigationSystemResponse)
def create_irrigation_system(
    payload: IrrigationSystemRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    if payload.zone_id is not None:
        zone = db.query(Zone).filter(
            Zone.id == payload.zone_id, Zone.tenant_id == current_user["tenant_id"]
        ).first()
        if not zone:
            raise HTTPException(status_code=422, detail="Zone not found for this tenant")
    system = IrrigationSystem(
        tenant_id=current_user["tenant_id"],
        system_name=payload.system_name,
        irrigation_type=payload.irrigation_type,
        zone_id=payload.zone_id,
        scheduled_frequency_minutes=payload.scheduled_frequency_minutes,
        water_per_cycle_liters=payload.water_per_cycle_liters,
        soil_moisture_target_percent=payload.soil_moisture_target_percent,
        status=payload.status,
        optimization_enabled=payload.optimization_enabled,
    )
    db.add(system)
    db.commit()
    db.refresh(system)
    _record_water_action(
        db, current_user, "water_irrigation_system_created", "irrigation_system", system.id,
        {"name": system.system_name, "zone_id": system.zone_id, "irrigation_type": system.irrigation_type},
    )
    return {
        "id": system.id,
        "system_name": system.system_name,
        "irrigation_type": system.irrigation_type,
        "status": system.status,
        "scheduled_frequency_minutes": system.scheduled_frequency_minutes,
        "last_watering": None,
        "next_scheduled_watering": None,
        "water_per_cycle_liters": system.water_per_cycle_liters,
        "optimization_enabled": system.optimization_enabled,
        "zone_id": system.zone_id,
        "soil_moisture_target_percent": system.soil_moisture_target_percent,
    }


@router.put("/irrigation/{system_id}", response_model=IrrigationSystemResponse)
def update_irrigation_system(
    system_id: int,
    payload: IrrigationSystemUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    system = _tenant_record(db, IrrigationSystem, system_id, current_user["tenant_id"], "Irrigation system")
    updates = _apply_updates(system, payload, {"zone_id", "scheduled_frequency_minutes", "water_per_cycle_liters"})
    if updates.get("zone_id"):
        zone = db.query(Zone).filter(
            Zone.id == updates["zone_id"], Zone.tenant_id == current_user["tenant_id"]
        ).first()
        if not zone:
            raise HTTPException(status_code=422, detail="Zone not found for this tenant")
    db.commit()
    db.refresh(system)
    _record_water_action(db, current_user, "water_irrigation_system_updated", "irrigation_system", system.id, updates)
    return {
        "id": system.id,
        "system_name": system.system_name,
        "irrigation_type": system.irrigation_type,
        "status": system.status,
        "scheduled_frequency_minutes": system.scheduled_frequency_minutes,
        "last_watering": system.last_watering.isoformat() if system.last_watering else None,
        "next_scheduled_watering": system.next_scheduled_watering.isoformat() if system.next_scheduled_watering else None,
        "water_per_cycle_liters": system.water_per_cycle_liters,
        "optimization_enabled": system.optimization_enabled,
        "zone_id": system.zone_id,
        "soil_moisture_target_percent": system.soil_moisture_target_percent,
    }


@router.delete("/irrigation/{system_id}")
def delete_irrigation_system(
    system_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    system = _tenant_record(db, IrrigationSystem, system_id, current_user["tenant_id"], "Irrigation system")
    details = {"name": system.system_name, "irrigation_type": system.irrigation_type}
    db.delete(system)
    db.commit()
    _record_water_action(db, current_user, "water_irrigation_system_deleted", "irrigation_system", system_id, details)
    return {"message": "Irrigation system deleted"}


@router.post("/quality", response_model=WaterQualityReadingResponse)
def record_water_quality(
    payload: WaterQualityReadingRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    # Determine overall quality status based on readings
    overall_status = "good"
    if payload.contamination_detected or (payload.contaminant_level_ppm and payload.contaminant_level_ppm > 0.5):
        overall_status = "contaminated"
    elif (payload.ph_level and (payload.ph_level < 6.5 or payload.ph_level > 8.5)) or (
        payload.turbidity_ntu and payload.turbidity_ntu > 5.0
    ):
        overall_status = "poor"
    elif payload.bacterial_count_cfu_ml and payload.bacterial_count_cfu_ml > 100:
        overall_status = "fair"

    reading = WaterQualityReading(
        tenant_id=current_user["tenant_id"],
        reading_location=payload.reading_location,
        ph_level=payload.ph_level,
        turbidity_ntu=payload.turbidity_ntu,
        total_dissolved_solids_ppm=payload.total_dissolved_solids_ppm,
        chlorine_ppm=payload.chlorine_ppm,
        dissolved_oxygen_ppm=payload.dissolved_oxygen_ppm,
        temperature_celsius=payload.temperature_celsius,
        bacterial_count_cfu_ml=payload.bacterial_count_cfu_ml,
        contamination_detected=payload.contamination_detected,
        contamination_type=payload.contamination_type,
        contaminant_level_ppm=payload.contaminant_level_ppm,
        overall_quality_status=overall_status,
    )
    db.add(reading)
    db.commit()
    db.refresh(reading)
    _record_water_action(
        db, current_user, "water_quality_reading_recorded", "water_quality_reading", reading.id,
        {"location": reading.reading_location, "overall_quality_status": reading.overall_quality_status,
         "contamination_detected": reading.contamination_detected},
    )
    return {
        "id": reading.id,
        "reading_location": reading.reading_location,
        "ph_level": reading.ph_level,
        "turbidity_ntu": reading.turbidity_ntu,
        "total_dissolved_solids_ppm": reading.total_dissolved_solids_ppm,
        "chlorine_ppm": reading.chlorine_ppm,
        "dissolved_oxygen_ppm": reading.dissolved_oxygen_ppm,
        "temperature_celsius": reading.temperature_celsius,
        "bacterial_count_cfu_ml": reading.bacterial_count_cfu_ml,
        "contamination_detected": reading.contamination_detected,
        "contamination_type": reading.contamination_type,
        "overall_quality_status": reading.overall_quality_status,
        "created_at": reading.created_at.isoformat(),
    }


@router.get("/quality/{location}", response_model=List[WaterQualityReadingResponse])
def get_quality_readings(
    location: str,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    readings = (
        db.query(WaterQualityReading)
        .filter(WaterQualityReading.tenant_id == current_user["tenant_id"])
        .filter(WaterQualityReading.reading_location == location)
        .order_by(WaterQualityReading.created_at.desc())
        .limit(100)
        .all()
    )
    return [
        {
            "id": r.id,
            "reading_location": r.reading_location,
            "ph_level": r.ph_level,
            "turbidity_ntu": r.turbidity_ntu,
            "total_dissolved_solids_ppm": r.total_dissolved_solids_ppm,
            "chlorine_ppm": r.chlorine_ppm,
            "dissolved_oxygen_ppm": r.dissolved_oxygen_ppm,
            "temperature_celsius": r.temperature_celsius,
            "bacterial_count_cfu_ml": r.bacterial_count_cfu_ml,
            "contamination_detected": r.contamination_detected,
            "contamination_type": r.contamination_type,
            "overall_quality_status": r.overall_quality_status,
            "created_at": r.created_at.isoformat(),
        }
        for r in readings
    ]


@router.get("/recycling", response_model=List[WaterRecyclingLoopResponse])
def list_recycling_loops(db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    loops = (
        db.query(WaterRecyclingLoop)
        .filter(WaterRecyclingLoop.tenant_id == current_user["tenant_id"])
        .all()
    )
    return [
        {
            "id": l.id,
            "loop_name": l.loop_name,
            "loop_type": l.loop_type,
            "active": l.active,
            "daily_recycled_liters": l.daily_recycled_liters,
            "total_recycled_liters": l.total_recycled_liters,
            "efficiency_percent": l.efficiency_percent,
            "source_system": l.source_system,
            "destination_system": l.destination_system,
        }
        for l in loops
    ]


@router.post("/recycling", response_model=WaterRecyclingLoopResponse)
def create_recycling_loop(
    payload: WaterRecyclingLoopRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    loop = WaterRecyclingLoop(
        tenant_id=current_user["tenant_id"],
        loop_name=payload.loop_name,
        loop_type=payload.loop_type,
        source_system=payload.source_system,
        destination_system=payload.destination_system,
        active=payload.active,
        daily_recycled_liters=payload.daily_recycled_liters,
        total_recycled_liters=payload.total_recycled_liters,
        efficiency_percent=payload.efficiency_percent,
    )
    db.add(loop)
    db.commit()
    db.refresh(loop)
    _record_water_action(
        db, current_user, "water_recycling_loop_created", "water_recycling_loop", loop.id,
        {"name": loop.loop_name, "loop_type": loop.loop_type},
    )
    return {
        "id": loop.id,
        "loop_name": loop.loop_name,
        "loop_type": loop.loop_type,
        "active": loop.active,
        "daily_recycled_liters": loop.daily_recycled_liters,
        "total_recycled_liters": loop.total_recycled_liters,
        "efficiency_percent": loop.efficiency_percent,
        "source_system": loop.source_system,
        "destination_system": loop.destination_system,
    }


@router.put("/recycling/{loop_id}", response_model=WaterRecyclingLoopResponse)
def update_recycling_loop(
    loop_id: int,
    payload: WaterRecyclingLoopUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    loop = _tenant_record(db, WaterRecyclingLoop, loop_id, current_user["tenant_id"], "Recycling loop")
    updates = _apply_updates(loop, payload, {"source_system", "destination_system"})
    db.commit()
    db.refresh(loop)
    _record_water_action(db, current_user, "water_recycling_loop_updated", "water_recycling_loop", loop.id, updates)
    return {
        "id": loop.id,
        "loop_name": loop.loop_name,
        "loop_type": loop.loop_type,
        "active": loop.active,
        "daily_recycled_liters": loop.daily_recycled_liters,
        "total_recycled_liters": loop.total_recycled_liters,
        "efficiency_percent": loop.efficiency_percent,
        "source_system": loop.source_system,
        "destination_system": loop.destination_system,
    }


@router.delete("/recycling/{loop_id}")
def delete_recycling_loop(
    loop_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    loop = _tenant_record(db, WaterRecyclingLoop, loop_id, current_user["tenant_id"], "Recycling loop")
    details = {"name": loop.loop_name, "loop_type": loop.loop_type}
    db.delete(loop)
    db.commit()
    _record_water_action(db, current_user, "water_recycling_loop_deleted", "water_recycling_loop", loop_id, details)
    return {"message": "Recycling loop deleted"}


@router.post("/simulation/advance")
def advance_water_demo(
    payload: SimulationAdvanceRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    result = advance_water_simulation(db, current_user["tenant_id"], payload.step_hours)
    _record_water_action(
        db, current_user, "water_demo_simulation_advanced", "water_simulation",
        current_user["tenant_id"], {"step_hours": payload.step_hours, "result": result},
    )
    return result
