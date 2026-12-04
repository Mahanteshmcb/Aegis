"""
Waste management API - sorting, composting, recycling, and hazardous waste containment.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from typing import Optional, List
from sqlalchemy.orm import Session
from datetime import datetime

from backend.dependencies import get_db, get_current_user
from backend.audit_utils import record_actor_audit_event
from backend.blockchain_connector import get_blockchain_connector
from backend.models.waste import (
    WasteContainer,
    WasteSortingLog,
    CompostingProcess,
    RecyclingProcess,
    HazardousWasteStorage,
    WasteProcessingLog,
    WasteMetrics,
)
from backend.services.domain_simulation import advance_waste_simulation

router = APIRouter(prefix="/api/v1/waste", tags=["waste"])


def _record_waste_action(db, actor, event_type, entity_type, entity_id, details):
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

class WasteContainerRequest(BaseModel):
    container_name: str
    waste_type: str
    capacity_kg: float
    location: Optional[str] = None
    emptying_frequency_days: Optional[int] = 7


class WasteContainerResponse(BaseModel):
    id: int
    container_name: str
    waste_type: str
    capacity_kg: float
    current_load_kg: float
    location: Optional[str]
    active: bool
    last_emptied: Optional[str]
    emptying_frequency_days: int = 7


class WasteContainerUpdate(BaseModel):
    container_name: Optional[str] = None
    waste_type: Optional[str] = None
    capacity_kg: Optional[float] = Field(default=None, gt=0)
    current_load_kg: Optional[float] = Field(default=None, ge=0)
    location: Optional[str] = None
    active: Optional[bool] = None
    last_emptied: Optional[datetime] = None
    emptying_frequency_days: Optional[int] = Field(default=None, gt=0)


class WasteSortingLogRequest(BaseModel):
    waste_type: str
    weight_kg: float
    source_location: Optional[str] = None
    destination_container: Optional[str] = None
    sorting_method: str
    contamination_detected: Optional[bool] = False
    contamination_type: Optional[str] = None


class WasteSortingLogResponse(BaseModel):
    id: int
    waste_type: str
    weight_kg: float
    source_location: Optional[str]
    destination_container: Optional[str]
    sorting_method: str
    contamination_detected: bool
    contamination_type: Optional[str]
    quality_score: Optional[float]
    processed_at: str


class CompostingProcessRequest(BaseModel):
    process_name: str
    pile_id: str
    organic_input_kg: float
    current_weight_kg: Optional[float] = Field(default=None, ge=0)
    moisture_percent: Optional[float] = None
    temperature_celsius: Optional[float] = None
    carbon_nitrogen_ratio: Optional[float] = None
    status: str = "preparing"
    stage: Optional[str] = None
    expected_completion: Optional[datetime] = None


class CompostingProcessResponse(BaseModel):
    id: int
    process_name: str
    pile_id: str
    status: str
    organic_input_kg: float
    current_weight_kg: float
    moisture_percent: Optional[float]
    temperature_celsius: Optional[float]
    stage: Optional[str]
    completed_at: Optional[str]
    compost_output_kg: float
    carbon_nitrogen_ratio: Optional[float] = None
    expected_completion: Optional[str] = None
    pathogen_tested: bool = False
    pathogen_safe: Optional[bool] = None


class CompostingProcessUpdate(BaseModel):
    process_name: Optional[str] = None
    pile_id: Optional[str] = None
    status: Optional[str] = None
    current_weight_kg: Optional[float] = Field(default=None, ge=0)
    moisture_percent: Optional[float] = Field(default=None, ge=0, le=100)
    temperature_celsius: Optional[float] = None
    carbon_nitrogen_ratio: Optional[float] = Field(default=None, gt=0)
    stage: Optional[str] = None
    expected_completion: Optional[datetime] = None
    pathogen_tested: Optional[bool] = None
    pathogen_safe: Optional[bool] = None


class RecyclingProcessRequest(BaseModel):
    process_name: str
    material_type: str
    input_weight_kg: float
    processing_method: Optional[str] = None
    destination_facility: Optional[str] = None
    current_weight_kg: Optional[float] = Field(default=None, ge=0)
    status: str = "pending"
    recovery_rate_percent: float = Field(default=0, ge=0, le=100)
    output_material_type: Optional[str] = None
    cost_per_kg: Optional[float] = Field(default=None, ge=0)
    environmental_impact_score: Optional[float] = Field(default=None, ge=0)


class RecyclingProcessResponse(BaseModel):
    id: int
    process_name: str
    material_type: str
    input_weight_kg: float
    current_weight_kg: float
    status: str
    recovery_rate_percent: float
    output_weight_kg: float
    completed_at: Optional[str]
    environmental_impact_score: Optional[float]
    output_material_type: Optional[str] = None
    destination_facility: Optional[str] = None
    processing_method: Optional[str] = None
    cost_per_kg: Optional[float] = None


class RecyclingProcessUpdate(BaseModel):
    process_name: Optional[str] = None
    material_type: Optional[str] = None
    current_weight_kg: Optional[float] = Field(default=None, ge=0)
    status: Optional[str] = None
    recovery_rate_percent: Optional[float] = Field(default=None, ge=0, le=100)
    output_material_type: Optional[str] = None
    destination_facility: Optional[str] = None
    processing_method: Optional[str] = None
    cost_per_kg: Optional[float] = Field(default=None, ge=0)
    environmental_impact_score: Optional[float] = Field(default=None, ge=0)


class HazardousWasteStorageRequest(BaseModel):
    container_id: str
    chemical_name: str
    chemical_type: str
    cas_number: Optional[str] = None
    hazard_classification: Optional[str] = None
    quantity_liters: float
    concentration_percent: Optional[float] = None
    physical_state: str
    storage_location: str
    storage_temperature_min: Optional[float] = None
    storage_temperature_max: Optional[float] = None
    ventilation_required: Optional[bool] = False
    container_condition: str = "good"
    is_sealed: bool = True
    leak_detection_sensor: bool = False
    last_inspected: Optional[datetime] = None
    inspection_interval_days: int = Field(default=30, gt=0)
    disposal_scheduled: Optional[datetime] = None
    disposal_facility: Optional[str] = None
    safety_data_sheet_available: bool = True


class HazardousWasteStorageResponse(BaseModel):
    id: int
    container_id: str
    chemical_name: str
    chemical_type: str
    cas_number: Optional[str]
    hazard_classification: Optional[str]
    quantity_liters: float
    storage_location: str
    container_condition: str
    is_sealed: bool
    last_inspected: Optional[str]
    disposal_scheduled: Optional[str]
    disposal_facility: Optional[str]
    concentration_percent: Optional[float] = None
    physical_state: Optional[str] = None
    storage_temperature_min: Optional[float] = None
    storage_temperature_max: Optional[float] = None
    leak_detection_sensor: bool = False
    ventilation_required: bool = False
    inspection_interval_days: int = 30
    safety_data_sheet_available: bool = True


class HazardousWasteStorageUpdate(BaseModel):
    container_id: Optional[str] = None
    chemical_name: Optional[str] = None
    chemical_type: Optional[str] = None
    cas_number: Optional[str] = None
    hazard_classification: Optional[str] = None
    quantity_liters: Optional[float] = Field(default=None, ge=0)
    concentration_percent: Optional[float] = Field(default=None, ge=0, le=100)
    physical_state: Optional[str] = None
    storage_location: Optional[str] = None
    storage_temperature_min: Optional[float] = None
    storage_temperature_max: Optional[float] = None
    container_condition: Optional[str] = None
    is_sealed: Optional[bool] = None
    leak_detection_sensor: Optional[bool] = None
    ventilation_required: Optional[bool] = None
    last_inspected: Optional[datetime] = None
    inspection_interval_days: Optional[int] = Field(default=None, gt=0)
    disposal_scheduled: Optional[datetime] = None
    disposal_facility: Optional[str] = None
    safety_data_sheet_available: Optional[bool] = None


class WasteProcessingLogRequest(BaseModel):
    operation_type: str
    waste_category: str
    input_weight_kg: float
    output_weight_kg: Optional[float] = None
    energy_consumed_kwh: Optional[float] = None
    emissions_kg_co2: Optional[float] = None
    operator: Optional[str] = None
    notes: Optional[str] = None


class WasteProcessingLogResponse(BaseModel):
    id: int
    operation_type: str
    waste_category: str
    input_weight_kg: float
    output_weight_kg: Optional[float]
    processing_efficiency_percent: Optional[float]
    completed_at: str


class WasteMetricsResponse(BaseModel):
    id: int
    metric_date: str
    total_waste_collected_kg: float
    organic_waste_kg: float
    recyclable_waste_kg: float
    hazardous_waste_kg: float
    compost_produced_kg: float
    recycled_material_kg: float
    recycling_rate_percent: float
    waste_diversion_rate_percent: float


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


def _apply_updates(record, payload: BaseModel, nullable_fields: set[str]) -> dict:
    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        if value is None and field not in nullable_fields:
            raise HTTPException(status_code=422, detail=f"{field} cannot be null")
        setattr(record, field, value)
    return updates


def _get_or_create_metrics(db: Session, tenant_id: int) -> WasteMetrics:
    metrics = (
        db.query(WasteMetrics)
        .filter(WasteMetrics.tenant_id == tenant_id)
        .order_by(WasteMetrics.metric_date.desc())
        .first()
    )
    if not metrics:
        metrics = WasteMetrics(tenant_id=tenant_id)
        db.add(metrics)
        db.commit()
        db.refresh(metrics)
    return metrics


def _recalculate_metrics(metrics: WasteMetrics) -> None:
    total = metrics.total_waste_collected_kg
    if total > 0:
        metrics.recycling_rate_percent = (
            (metrics.recycled_material_kg / total) * 100
        ) if metrics.recycled_material_kg else 0.0
        metrics.waste_diversion_rate_percent = (
            (
                metrics.organic_waste_kg
                + metrics.recyclable_waste_kg
                + metrics.hazardous_waste_kg
                + metrics.compost_produced_kg
                + metrics.recycled_material_kg
                + metrics.inert_waste_kg
            )
            / total
        ) * 100
    else:
        metrics.recycling_rate_percent = 0.0
        metrics.waste_diversion_rate_percent = 0.0

@router.get("/containers", response_model=List[WasteContainerResponse])
def list_waste_containers(db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    containers = (
        db.query(WasteContainer)
        .filter(WasteContainer.tenant_id == current_user["tenant_id"])
        .all()
    )
    return [
        {
            "id": c.id,
            "container_name": c.container_name,
            "waste_type": c.waste_type,
            "capacity_kg": c.capacity_kg,
            "current_load_kg": c.current_load_kg,
            "location": c.location,
            "active": c.active,
            "last_emptied": c.last_emptied.isoformat() if c.last_emptied else None,
            "emptying_frequency_days": c.emptying_frequency_days,
        }
        for c in containers
    ]


@router.post("/containers", response_model=WasteContainerResponse)
def create_waste_container(
    payload: WasteContainerRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    container = WasteContainer(
        tenant_id=current_user["tenant_id"],
        container_name=payload.container_name,
        waste_type=payload.waste_type,
        capacity_kg=payload.capacity_kg,
        location=payload.location,
        emptying_frequency_days=payload.emptying_frequency_days,
    )
    db.add(container)
    db.commit()
    db.refresh(container)
    _record_waste_action(
        db, current_user, "waste_container_created", "waste_container", container.id,
        {"name": container.container_name, "waste_type": container.waste_type, "location": container.location},
    )
    return {
        "id": container.id,
        "container_name": container.container_name,
        "waste_type": container.waste_type,
        "capacity_kg": container.capacity_kg,
        "current_load_kg": container.current_load_kg,
        "location": container.location,
        "active": container.active,
        "last_emptied": container.last_emptied.isoformat() if container.last_emptied else None,
        "emptying_frequency_days": container.emptying_frequency_days,
    }


@router.put("/containers/{container_id}", response_model=WasteContainerResponse)
def update_waste_container(
    container_id: int,
    payload: WasteContainerUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    container = _tenant_record(db, WasteContainer, container_id, current_user["tenant_id"], "Waste container")
    updates = _apply_updates(container, payload, {"location", "last_emptied"})
    capacity = updates.get("capacity_kg", container.capacity_kg)
    current_load = updates.get("current_load_kg", container.current_load_kg)
    if current_load > capacity:
        raise HTTPException(status_code=422, detail="Current load cannot exceed container capacity")
    db.commit()
    db.refresh(container)
    _record_waste_action(db, current_user, "waste_container_updated", "waste_container", container.id, updates)
    return {
        "id": container.id,
        "container_name": container.container_name,
        "waste_type": container.waste_type,
        "capacity_kg": container.capacity_kg,
        "current_load_kg": container.current_load_kg,
        "location": container.location,
        "active": container.active,
        "last_emptied": container.last_emptied.isoformat() if container.last_emptied else None,
        "emptying_frequency_days": container.emptying_frequency_days,
    }


@router.delete("/containers/{container_id}")
def delete_waste_container(
    container_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    container = _tenant_record(db, WasteContainer, container_id, current_user["tenant_id"], "Waste container")
    details = {"name": container.container_name, "waste_type": container.waste_type}
    db.delete(container)
    db.commit()
    _record_waste_action(db, current_user, "waste_container_deleted", "waste_container", container_id, details)
    return {"message": "Waste container deleted"}


@router.post("/sorting", response_model=WasteSortingLogResponse)
def log_waste_sorting(
    payload: WasteSortingLogRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    # Calculate quality score based on contamination
    quality_score = 100.0
    if payload.contamination_detected:
        quality_score -= 30
    
    log = WasteSortingLog(
        tenant_id=current_user["tenant_id"],
        waste_type=payload.waste_type,
        weight_kg=payload.weight_kg,
        source_location=payload.source_location,
        destination_container=payload.destination_container,
        sorting_method=payload.sorting_method,
        contamination_detected=payload.contamination_detected,
        contamination_type=payload.contamination_type,
        quality_score=quality_score,
    )
    db.add(log)
    db.commit()
    db.refresh(log)

    metrics = _get_or_create_metrics(db, current_user["tenant_id"])
    metrics.total_waste_collected_kg += log.weight_kg
    if log.waste_type == "organic":
        metrics.organic_waste_kg += log.weight_kg
    elif log.waste_type == "recyclable":
        metrics.recyclable_waste_kg += log.weight_kg
    elif log.waste_type == "hazardous":
        metrics.hazardous_waste_kg += log.weight_kg
    elif log.waste_type == "inert":
        metrics.inert_waste_kg += log.weight_kg
    _recalculate_metrics(metrics)
    db.commit()
    _record_waste_action(
        db, current_user, "waste_sorting_recorded", "waste_sorting_log", log.id,
        {"waste_type": log.waste_type, "weight_kg": log.weight_kg,
         "contamination_detected": log.contamination_detected, "quality_score": log.quality_score},
    )

    return {
        "id": log.id,
        "waste_type": log.waste_type,
        "weight_kg": log.weight_kg,
        "source_location": log.source_location,
        "destination_container": log.destination_container,
        "sorting_method": log.sorting_method,
        "contamination_detected": log.contamination_detected,
        "contamination_type": log.contamination_type,
        "quality_score": log.quality_score,
        "processed_at": log.processed_at.isoformat(),
    }


@router.get("/sorting", response_model=List[WasteSortingLogResponse])
def get_sorting_logs(db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    logs = (
        db.query(WasteSortingLog)
        .filter(WasteSortingLog.tenant_id == current_user["tenant_id"])
        .order_by(WasteSortingLog.processed_at.desc())
        .limit(100)
        .all()
    )
    return [
        {
            "id": l.id,
            "waste_type": l.waste_type,
            "weight_kg": l.weight_kg,
            "source_location": l.source_location,
            "destination_container": l.destination_container,
            "sorting_method": l.sorting_method,
            "contamination_detected": l.contamination_detected,
            "contamination_type": l.contamination_type,
            "quality_score": l.quality_score,
            "processed_at": l.processed_at.isoformat(),
        }
        for l in logs
    ]


@router.post("/composting", response_model=CompostingProcessResponse)
def create_composting_process(
    payload: CompostingProcessRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    process = CompostingProcess(
        tenant_id=current_user["tenant_id"],
        process_name=payload.process_name,
        pile_id=payload.pile_id,
        organic_input_kg=payload.organic_input_kg,
        current_weight_kg=payload.current_weight_kg if payload.current_weight_kg is not None else payload.organic_input_kg,
        moisture_percent=payload.moisture_percent,
        temperature_celsius=payload.temperature_celsius,
        carbon_nitrogen_ratio=payload.carbon_nitrogen_ratio,
        status=payload.status,
        stage=payload.stage,
        expected_completion=payload.expected_completion,
        started_at=datetime.utcnow(),
    )
    db.add(process)
    db.commit()
    db.refresh(process)

    metrics = _get_or_create_metrics(db, current_user["tenant_id"])
    metrics.total_waste_collected_kg += process.organic_input_kg
    metrics.organic_waste_kg += process.organic_input_kg
    _recalculate_metrics(metrics)
    db.commit()
    _record_waste_action(
        db, current_user, "waste_composting_started", "composting_process", process.id,
        {"name": process.process_name, "pile_id": process.pile_id, "input_kg": process.organic_input_kg},
    )

    return {
        "id": process.id,
        "process_name": process.process_name,
        "pile_id": process.pile_id,
        "status": process.status,
        "organic_input_kg": process.organic_input_kg,
        "current_weight_kg": process.current_weight_kg,
        "moisture_percent": process.moisture_percent,
        "temperature_celsius": process.temperature_celsius,
        "stage": process.stage,
        "completed_at": None,
        "compost_output_kg": process.compost_output_kg,
    }


@router.get("/composting", response_model=List[CompostingProcessResponse])
def list_composting_processes(db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    processes = (
        db.query(CompostingProcess)
        .filter(CompostingProcess.tenant_id == current_user["tenant_id"])
        .all()
    )
    return [
        {
            "id": p.id,
            "process_name": p.process_name,
            "pile_id": p.pile_id,
            "status": p.status,
            "organic_input_kg": p.organic_input_kg,
            "current_weight_kg": p.current_weight_kg,
            "moisture_percent": p.moisture_percent,
            "temperature_celsius": p.temperature_celsius,
            "stage": p.stage,
            "completed_at": p.completed_at.isoformat() if p.completed_at else None,
            "compost_output_kg": p.compost_output_kg,
            "carbon_nitrogen_ratio": p.carbon_nitrogen_ratio,
            "expected_completion": p.expected_completion.isoformat() if p.expected_completion else None,
            "pathogen_tested": p.pathogen_tested,
            "pathogen_safe": p.pathogen_safe,
        }
        for p in processes
    ]


@router.put("/composting/{process_id}", response_model=CompostingProcessResponse)
def update_composting_process(
    process_id: int,
    payload: CompostingProcessUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    process = _tenant_record(db, CompostingProcess, process_id, current_user["tenant_id"], "Composting process")
    updates = _apply_updates(
        process,
        payload,
        {"moisture_percent", "temperature_celsius", "stage", "expected_completion", "pathogen_safe"},
    )
    db.commit()
    db.refresh(process)
    _record_waste_action(db, current_user, "waste_composting_process_updated", "composting_process", process.id, updates)
    return {
        "id": process.id,
        "process_name": process.process_name,
        "pile_id": process.pile_id,
        "status": process.status,
        "organic_input_kg": process.organic_input_kg,
        "current_weight_kg": process.current_weight_kg,
        "moisture_percent": process.moisture_percent,
        "temperature_celsius": process.temperature_celsius,
        "stage": process.stage,
        "completed_at": process.completed_at.isoformat() if process.completed_at else None,
        "compost_output_kg": process.compost_output_kg,
        "carbon_nitrogen_ratio": process.carbon_nitrogen_ratio,
        "expected_completion": process.expected_completion.isoformat() if process.expected_completion else None,
        "pathogen_tested": process.pathogen_tested,
        "pathogen_safe": process.pathogen_safe,
    }


@router.post("/recycling", response_model=RecyclingProcessResponse)
def create_recycling_process(
    payload: RecyclingProcessRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    process = RecyclingProcess(
        tenant_id=current_user["tenant_id"],
        process_name=payload.process_name,
        material_type=payload.material_type,
        input_weight_kg=payload.input_weight_kg,
        current_weight_kg=payload.current_weight_kg if payload.current_weight_kg is not None else payload.input_weight_kg,
        status=payload.status,
        recovery_rate_percent=payload.recovery_rate_percent,
        output_material_type=payload.output_material_type,
        processing_method=payload.processing_method,
        destination_facility=payload.destination_facility,
        cost_per_kg=payload.cost_per_kg,
        environmental_impact_score=payload.environmental_impact_score,
        started_at=datetime.utcnow(),
    )
    db.add(process)
    db.commit()
    db.refresh(process)

    metrics = _get_or_create_metrics(db, current_user["tenant_id"])
    metrics.total_waste_collected_kg += process.input_weight_kg
    metrics.recyclable_waste_kg += process.input_weight_kg
    _recalculate_metrics(metrics)
    db.commit()
    _record_waste_action(
        db, current_user, "waste_recycling_started", "recycling_process", process.id,
        {"name": process.process_name, "material_type": process.material_type,
         "input_weight_kg": process.input_weight_kg},
    )

    return {
        "id": process.id,
        "process_name": process.process_name,
        "material_type": process.material_type,
        "input_weight_kg": process.input_weight_kg,
        "current_weight_kg": process.current_weight_kg,
        "status": process.status,
        "recovery_rate_percent": process.recovery_rate_percent,
        "output_weight_kg": process.output_weight_kg,
        "completed_at": None,
        "environmental_impact_score": process.environmental_impact_score,
    }


@router.get("/recycling", response_model=List[RecyclingProcessResponse])
def list_recycling_processes(db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    processes = (
        db.query(RecyclingProcess)
        .filter(RecyclingProcess.tenant_id == current_user["tenant_id"])
        .all()
    )
    return [
        {
            "id": p.id,
            "process_name": p.process_name,
            "material_type": p.material_type,
            "input_weight_kg": p.input_weight_kg,
            "current_weight_kg": p.current_weight_kg,
            "status": p.status,
            "recovery_rate_percent": p.recovery_rate_percent,
            "output_weight_kg": p.output_weight_kg,
            "completed_at": p.completed_at.isoformat() if p.completed_at else None,
            "environmental_impact_score": p.environmental_impact_score,
            "output_material_type": p.output_material_type,
            "destination_facility": p.destination_facility,
            "processing_method": p.processing_method,
            "cost_per_kg": p.cost_per_kg,
        }
        for p in processes
    ]


@router.put("/recycling/{process_id}", response_model=RecyclingProcessResponse)
def update_recycling_process(
    process_id: int,
    payload: RecyclingProcessUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    process = _tenant_record(db, RecyclingProcess, process_id, current_user["tenant_id"], "Recycling process")
    updates = _apply_updates(
        process,
        payload,
        {"output_material_type", "destination_facility", "processing_method", "cost_per_kg", "environmental_impact_score"},
    )
    db.commit()
    db.refresh(process)
    _record_waste_action(db, current_user, "waste_recycling_process_updated", "recycling_process", process.id, updates)
    return {
        "id": process.id,
        "process_name": process.process_name,
        "material_type": process.material_type,
        "input_weight_kg": process.input_weight_kg,
        "current_weight_kg": process.current_weight_kg,
        "status": process.status,
        "recovery_rate_percent": process.recovery_rate_percent,
        "output_weight_kg": process.output_weight_kg,
        "completed_at": process.completed_at.isoformat() if process.completed_at else None,
        "environmental_impact_score": process.environmental_impact_score,
        "output_material_type": process.output_material_type,
        "destination_facility": process.destination_facility,
        "processing_method": process.processing_method,
        "cost_per_kg": process.cost_per_kg,
    }


@router.post("/hazardous", response_model=HazardousWasteStorageResponse)
def create_hazardous_waste_storage(
    payload: HazardousWasteStorageRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    storage = HazardousWasteStorage(
        tenant_id=current_user["tenant_id"],
        container_id=payload.container_id,
        chemical_name=payload.chemical_name,
        chemical_type=payload.chemical_type,
        cas_number=payload.cas_number,
        quantity_liters=payload.quantity_liters,
        concentration_percent=payload.concentration_percent,
        hazard_classification=payload.hazard_classification,
        physical_state=payload.physical_state,
        storage_location=payload.storage_location,
        storage_temperature_min=payload.storage_temperature_min,
        storage_temperature_max=payload.storage_temperature_max,
        ventilation_required=payload.ventilation_required,
        container_condition=payload.container_condition,
        is_sealed=payload.is_sealed,
        leak_detection_sensor=payload.leak_detection_sensor,
        last_inspected=payload.last_inspected or datetime.utcnow(),
        inspection_interval_days=payload.inspection_interval_days,
        disposal_scheduled=payload.disposal_scheduled,
        disposal_facility=payload.disposal_facility,
        safety_data_sheet_available=payload.safety_data_sheet_available,
    )
    db.add(storage)
    db.commit()
    db.refresh(storage)

    metrics = _get_or_create_metrics(db, current_user["tenant_id"])
    metrics.total_waste_collected_kg += storage.quantity_liters
    metrics.hazardous_waste_kg += storage.quantity_liters
    _recalculate_metrics(metrics)
    db.commit()
    _record_waste_action(
        db, current_user, "hazardous_waste_registered", "hazardous_waste_storage", storage.id,
        {"chemical_name": storage.chemical_name, "chemical_type": storage.chemical_type,
         "quantity_liters": storage.quantity_liters, "storage_location": storage.storage_location},
    )

    return {
        "id": storage.id,
        "container_id": storage.container_id,
        "chemical_name": storage.chemical_name,
        "chemical_type": storage.chemical_type,
        "cas_number": storage.cas_number,
        "hazard_classification": storage.hazard_classification,
        "quantity_liters": storage.quantity_liters,
        "storage_location": storage.storage_location,
        "container_condition": storage.container_condition,
        "is_sealed": storage.is_sealed,
        "last_inspected": storage.last_inspected.isoformat(),
        "disposal_scheduled": storage.disposal_scheduled.isoformat() if storage.disposal_scheduled else None,
        "disposal_facility": storage.disposal_facility,
        "concentration_percent": storage.concentration_percent,
        "physical_state": storage.physical_state,
        "storage_temperature_min": storage.storage_temperature_min,
        "storage_temperature_max": storage.storage_temperature_max,
        "leak_detection_sensor": storage.leak_detection_sensor,
        "ventilation_required": storage.ventilation_required,
        "inspection_interval_days": storage.inspection_interval_days,
        "safety_data_sheet_available": storage.safety_data_sheet_available,
    }


@router.get("/hazardous", response_model=List[HazardousWasteStorageResponse])
def list_hazardous_waste(db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    storages = (
        db.query(HazardousWasteStorage)
        .filter(HazardousWasteStorage.tenant_id == current_user["tenant_id"])
        .all()
    )
    return [
        {
            "id": s.id,
            "container_id": s.container_id,
            "chemical_name": s.chemical_name,
            "chemical_type": s.chemical_type,
            "cas_number": s.cas_number,
            "hazard_classification": s.hazard_classification,
            "quantity_liters": s.quantity_liters,
            "storage_location": s.storage_location,
            "container_condition": s.container_condition,
            "is_sealed": s.is_sealed,
            "last_inspected": s.last_inspected.isoformat(),
            "disposal_scheduled": s.disposal_scheduled.isoformat() if s.disposal_scheduled else None,
            "disposal_facility": s.disposal_facility,
            "concentration_percent": s.concentration_percent,
            "physical_state": s.physical_state,
            "storage_temperature_min": s.storage_temperature_min,
            "storage_temperature_max": s.storage_temperature_max,
            "leak_detection_sensor": s.leak_detection_sensor,
            "ventilation_required": s.ventilation_required,
            "inspection_interval_days": s.inspection_interval_days,
            "safety_data_sheet_available": s.safety_data_sheet_available,
        }
        for s in storages
    ]


@router.put("/hazardous/{storage_id}", response_model=HazardousWasteStorageResponse)
def update_hazardous_waste_storage(
    storage_id: int,
    payload: HazardousWasteStorageUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    storage = _tenant_record(db, HazardousWasteStorage, storage_id, current_user["tenant_id"], "Hazardous storage record")
    previous_quantity = float(storage.quantity_liters or 0)
    updates = _apply_updates(
        storage,
        payload,
        {
            "cas_number", "hazard_classification", "concentration_percent",
            "storage_temperature_min", "storage_temperature_max", "last_inspected",
            "disposal_scheduled", "disposal_facility",
        },
    )
    if storage.storage_temperature_min is not None and storage.storage_temperature_max is not None:
        if storage.storage_temperature_min > storage.storage_temperature_max:
            raise HTTPException(status_code=422, detail="Minimum storage temperature cannot exceed maximum")
    db.commit()
    db.refresh(storage)
    quantity_delta = float(storage.quantity_liters or 0) - previous_quantity
    if quantity_delta:
        metrics = _get_or_create_metrics(db, current_user["tenant_id"])
        metrics.total_waste_collected_kg += quantity_delta
        metrics.hazardous_waste_kg += quantity_delta
        _recalculate_metrics(metrics)
        db.commit()
    _record_waste_action(db, current_user, "hazardous_waste_updated", "hazardous_waste_storage", storage.id, updates)
    return {
        "id": storage.id,
        "container_id": storage.container_id,
        "chemical_name": storage.chemical_name,
        "chemical_type": storage.chemical_type,
        "cas_number": storage.cas_number,
        "hazard_classification": storage.hazard_classification,
        "quantity_liters": storage.quantity_liters,
        "storage_location": storage.storage_location,
        "container_condition": storage.container_condition,
        "is_sealed": storage.is_sealed,
        "last_inspected": storage.last_inspected.isoformat() if storage.last_inspected else None,
        "disposal_scheduled": storage.disposal_scheduled.isoformat() if storage.disposal_scheduled else None,
        "disposal_facility": storage.disposal_facility,
        "concentration_percent": storage.concentration_percent,
        "physical_state": storage.physical_state,
        "storage_temperature_min": storage.storage_temperature_min,
        "storage_temperature_max": storage.storage_temperature_max,
        "leak_detection_sensor": storage.leak_detection_sensor,
        "ventilation_required": storage.ventilation_required,
        "inspection_interval_days": storage.inspection_interval_days,
        "safety_data_sheet_available": storage.safety_data_sheet_available,
    }


@router.delete("/hazardous/{storage_id}")
def delete_hazardous_waste_storage(
    storage_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    storage = _tenant_record(db, HazardousWasteStorage, storage_id, current_user["tenant_id"], "Hazardous storage record")
    quantity = float(storage.quantity_liters or 0)
    details = {"chemical_name": storage.chemical_name, "quantity_liters": quantity}
    db.delete(storage)
    metrics = _get_or_create_metrics(db, current_user["tenant_id"])
    metrics.total_waste_collected_kg -= quantity
    metrics.hazardous_waste_kg -= quantity
    _recalculate_metrics(metrics)
    db.commit()
    _record_waste_action(db, current_user, "hazardous_waste_deleted", "hazardous_waste_storage", storage_id, details)
    return {"message": "Hazardous storage record deleted"}


@router.post("/processing", response_model=WasteProcessingLogResponse)
def log_waste_processing(
    payload: WasteProcessingLogRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    # Calculate processing efficiency
    efficiency = 0.0
    if payload.output_weight_kg and payload.input_weight_kg > 0:
        efficiency = (payload.output_weight_kg / payload.input_weight_kg) * 100
    
    log = WasteProcessingLog(
        tenant_id=current_user["tenant_id"],
        operation_type=payload.operation_type,
        waste_category=payload.waste_category,
        input_weight_kg=payload.input_weight_kg,
        output_weight_kg=payload.output_weight_kg,
        processing_efficiency_percent=efficiency,
        energy_consumed_kwh=payload.energy_consumed_kwh,
        emissions_kg_co2=payload.emissions_kg_co2,
        processing_time_hours=1.0,
        operator=payload.operator,
        notes=payload.notes,
    )
    db.add(log)
    db.commit()
    db.refresh(log)

    metrics = _get_or_create_metrics(db, current_user["tenant_id"])
    if log.emissions_kg_co2:
        metrics.total_emissions_kg_co2 += log.emissions_kg_co2
    _recalculate_metrics(metrics)
    db.commit()
    _record_waste_action(
        db, current_user, "waste_processing_recorded", "waste_processing_log", log.id,
        {"operation_type": log.operation_type, "waste_category": log.waste_category,
         "input_weight_kg": log.input_weight_kg, "output_weight_kg": log.output_weight_kg},
    )

    return {
        "id": log.id,
        "operation_type": log.operation_type,
        "waste_category": log.waste_category,
        "input_weight_kg": log.input_weight_kg,
        "output_weight_kg": log.output_weight_kg,
        "processing_efficiency_percent": log.processing_efficiency_percent,
        "completed_at": log.completed_at.isoformat(),
    }


@router.get("/processing", response_model=List[WasteProcessingLogResponse])
def list_waste_processing_logs(db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    logs = (
        db.query(WasteProcessingLog)
        .filter(WasteProcessingLog.tenant_id == current_user["tenant_id"])
        .order_by(WasteProcessingLog.completed_at.desc())
        .all()
    )
    return [
        {
            "id": l.id,
            "operation_type": l.operation_type,
            "waste_category": l.waste_category,
            "input_weight_kg": l.input_weight_kg,
            "output_weight_kg": l.output_weight_kg,
            "processing_efficiency_percent": l.processing_efficiency_percent,
            "completed_at": l.completed_at.isoformat(),
        }
        for l in logs
    ]


@router.get("/metrics", response_model=WasteMetricsResponse)
def get_waste_metrics(db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    # Get latest metrics or create new ones
    metrics = (
        db.query(WasteMetrics)
        .filter(WasteMetrics.tenant_id == current_user["tenant_id"])
        .order_by(WasteMetrics.metric_date.desc())
        .first()
    )
    
    if not metrics:
        metrics = WasteMetrics(tenant_id=current_user["tenant_id"])
        db.add(metrics)
        db.commit()
        db.refresh(metrics)
    
    return {
        "id": metrics.id,
        "metric_date": metrics.metric_date.isoformat(),
        "total_waste_collected_kg": metrics.total_waste_collected_kg,
        "organic_waste_kg": metrics.organic_waste_kg,
        "recyclable_waste_kg": metrics.recyclable_waste_kg,
        "hazardous_waste_kg": metrics.hazardous_waste_kg,
        "compost_produced_kg": metrics.compost_produced_kg,
        "recycled_material_kg": metrics.recycled_material_kg,
        "recycling_rate_percent": metrics.recycling_rate_percent,
        "waste_diversion_rate_percent": metrics.waste_diversion_rate_percent,
    }


@router.post("/simulation/advance")
def advance_waste_demo(
    payload: SimulationAdvanceRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    result = advance_waste_simulation(db, current_user["tenant_id"], payload.step_hours)
    _record_waste_action(
        db, current_user, "waste_demo_simulation_advanced", "waste_simulation",
        current_user["tenant_id"], {"step_hours": payload.step_hours, "result": result},
    )
    return result
