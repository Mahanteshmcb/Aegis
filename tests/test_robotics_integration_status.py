import pytest
from unittest.mock import MagicMock


@pytest.mark.parametrize("vryndara_connected", [False, True])
def test_robotics_integrations_distinguish_transport_from_tenant_operation(
    client,
    monkeypatch,
    vryndara_connected,
):
    fleet = MagicMock()
    fleet.address = "localhost:50053"
    fleet.is_connected = True
    monkeypatch.setattr("backend.routers.robotics.get_robotics_connector", lambda: fleet)

    vryndara = MagicMock()
    vryndara.health_check.return_value = vryndara_connected
    monkeypatch.setattr("backend.routers.research.get_vryndara_connector", lambda: vryndara)

    response = client.get(
        "/api/v1/robotics/integrations",
        headers={"Authorization": "Bearer test-token"},
    )

    assert response.status_code == 200
    result = response.json()
    assert result["execution_mode"] == "simulation"
    assert result["fleet_grpc"]["connected"] is True
    assert result["vryndara_grpc"]["connected"] is vryndara_connected
    assert "tenant-scoped round trips are not independently verified" in result["vryndara_grpc"]["description"]
    assert result["ros2"]["hardware_control_enabled"] is False
    assert "safety limits" in result["ros2"]["reason"]
