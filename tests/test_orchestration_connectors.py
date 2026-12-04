from datetime import datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import BackgroundTasks

from backend import config
from backend.grpc_security import grpc_tls_settings_from_config
from backend.routers import orchestration


@pytest.mark.asyncio
async def test_orchestration_initializes_connectors_from_runtime_settings(monkeypatch):
    monkeypatch.setattr(orchestration, "_orchestration_initialized", False)
    monkeypatch.setattr(orchestration, "_vryndara_connector", None)
    monkeypatch.setattr(orchestration, "_robotics_connector", None)

    vryndara = MagicMock()
    robotics = MagicMock()
    vryndara_factory = MagicMock(return_value=vryndara)
    robotics_factory = MagicMock(return_value=robotics)
    initialize = AsyncMock()
    monkeypatch.setattr(orchestration, "VryndaraConnector", vryndara_factory)
    monkeypatch.setattr(orchestration, "RoboticsConnector", robotics_factory)
    monkeypatch.setattr(orchestration, "initialize_orchestration_engine", initialize)
    monkeypatch.setattr(orchestration, "_record_orchestration_action", MagicMock())

    response = await orchestration.initialize_engine(
        zone_configs=[
            orchestration.ZoneConfig(
                zone_id=7,
                crop_sequence=[],
                companion_pairs=[],
                rotation_cycle_days=30,
                last_rotation=datetime(2026, 1, 1),
                soil_health_targets={},
                pest_monitoring_days=7,
            )
        ],
        background_tasks=BackgroundTasks(),
        current_user={"tenant_id": 1},
        db=MagicMock(),
    )

    assert response["status"] == "active"
    vryndara_factory.assert_called_once_with(
        kernel_address=f"{config.settings.vryndara_host}:{config.settings.vryndara_port}",
        fallback_mode=config.settings.vryndara_fallback_enabled,
        timeout=config.settings.vryndara_timeout,
        tls=grpc_tls_settings_from_config(config.settings),
    )
    robotics_factory.assert_called_once_with(
        host=config.settings.robotics_host,
        port=config.settings.robotics_port,
        timeout=config.settings.robotics_timeout,
        fallback_mode=config.settings.robotics_fallback_enabled,
        max_workers=config.settings.grpc_max_workers,
        keepalive_time_ms=config.settings.grpc_keepalive_time_ms,
        keepalive_timeout_ms=config.settings.grpc_keepalive_timeout_ms,
        max_concurrent_streams=config.settings.grpc_max_concurrent_streams,
        compression_enabled=config.settings.grpc_compression_enabled,
        tls=grpc_tls_settings_from_config(config.settings),
    )
    initialize.assert_awaited_once()
