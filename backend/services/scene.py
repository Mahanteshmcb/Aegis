"""Services for scene entity management and realtime broadcasting."""
from typing import Dict, Any
from backend import realtime


async def broadcast_entity_update(entity: Dict[str, Any], tenant_id: int | None):
    """Broadcast a single entity update to authenticated tenant clients."""
    try:
        await realtime.emit_tenant_event("scene:entity_update", entity, tenant_id)
    except Exception:
        # Best-effort broadcast; don't fail the request if realtime is unavailable
        realtime.logger.exception("Failed to broadcast scene entity update")
