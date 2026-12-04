export const normalizeRoutePoints = (robot) => {
  const route = robot?.reported_route;
  if (!route || typeof route.source !== 'string' || !route.source.trim()) return [];
  const waypoints = Array.isArray(route.waypoints) ? route.waypoints : [];
  return waypoints.slice(0, 100).reduce((points, point) => {
    const values = Array.isArray(point)
      ? point.slice(0, 3)
      : point && typeof point === 'object'
        ? [point.x, point.y, point.z]
        : [];
    if (values.length !== 3 || values.some((value) => value === null || value === undefined || !Number.isFinite(Number(value)))) return points;
    const normalized = values.map(Number);
    if (normalized.some((value) => Math.abs(value) > 100000)) return points;
    points.push(normalized);
    return points;
  }, []);
};

export const getSimulatedPositionOffset = (asset) => {
  if (asset?.state?.simulation?.model !== 'robot_point_kinematics_demo') return [0, 0, 0];
  const rawPosition = asset?.position;
  const position = Array.isArray(rawPosition)
    ? rawPosition.slice(0, 3)
    : rawPosition && typeof rawPosition === 'object'
      ? [rawPosition.x, rawPosition.y, rawPosition.z]
      : [];
  const rawOrigin = asset?.state?.simulation_origin_position;
  const origin = Array.isArray(rawOrigin)
    ? rawOrigin.slice(0, 3)
    : rawOrigin && typeof rawOrigin === 'object'
      ? [rawOrigin.x, rawOrigin.y, rawOrigin.z]
      : [];
  if (position.length !== 3 || origin.length !== 3
    || [...position, ...origin].some((value) => value === null || value === undefined || !Number.isFinite(Number(value)))) {
    return [0, 0, 0];
  }
  return position.map((value, index) => Number(value) - Number(origin[index]));
};

export const resolveSceneAssetPlacement = ({ asset, zone, slot, count, kind }) => {
  const rawPosition = asset?.position;
  const coordinates = Array.isArray(rawPosition)
    ? rawPosition.slice(0, 3)
    : rawPosition && typeof rawPosition === 'object'
      ? [rawPosition.x, rawPosition.y, rawPosition.z]
      : [];
  const hasCoordinates = coordinates.length === 3
    && coordinates.every((value) => value !== null && value !== undefined && Number.isFinite(Number(value)));
  const positionIsInferred = asset?.spatial_status !== 'surveyed';
  if (asset?.position_configured === true || (!positionIsInferred && hasCoordinates)) {
    return {
      position: hasCoordinates ? coordinates.map(Number) : [0, 0, 0],
      position_inferred: positionIsInferred,
    };
  }
  const simulatedOffset = getSimulatedPositionOffset(asset);

  if (zone) {
    const zonePosition = Array.isArray(zone.position)
      ? zone.position
      : [zone.position?.x, zone.position?.y, zone.position?.z];
    const zoneSize = Array.isArray(zone.size) ? zone.size : [36, 8, 24];
    const zoneX = Number.isFinite(Number(zonePosition[0])) ? Number(zonePosition[0]) : 0;
    const zoneY = Number.isFinite(Number(zonePosition[1])) ? Number(zonePosition[1]) : 0;
    const zoneZ = Number.isFinite(Number(zonePosition[2])) ? Number(zonePosition[2]) : 0;
    const width = Math.max(Number(zoneSize[0]) || 36, 12);
    const depth = Math.max(Number(zoneSize[2]) || 24, 12);
    const safeCount = Math.max(1, count);
    const columns = Math.max(1, Math.ceil(Math.sqrt(safeCount * width / depth)));
    const rows = Math.max(1, Math.ceil(safeCount / columns));
    const usableWidth = width * 0.84;
    const usableDepth = depth * 0.78;
    const column = slot % columns;
    const row = Math.floor(slot / columns);
    return {
      position: [
        zoneX - usableWidth / 2 + (column + 0.5) * usableWidth / columns,
        zoneY + (kind === 'sensor' ? 2 : 1),
        zoneZ - usableDepth / 2 + (row + 0.5) * usableDepth / rows,
      ].map((value, index) => value + simulatedOffset[index]),
      position_inferred: positionIsInferred,
    };
  }

  const safeCount = Math.max(1, count);
  const columns = Math.ceil(Math.sqrt(safeCount));
  const rows = Math.ceil(safeCount / columns);
  return {
    position: [
      (slot % columns - (columns - 1) / 2) * 18,
      kind === 'sensor' ? 2 : 1,
      (Math.floor(slot / columns) - (rows - 1) / 2) * 12,
    ].map((value, index) => value + simulatedOffset[index]),
    position_inferred: positionIsInferred,
  };
};

export const hasReportedRoute = (robot) => normalizeRoutePoints(robot).length >= 2;

export const sensorCoverageRadius = (sensor) => {
  const radius = Number(sensor?.state?.coverage_radius_m);
  return Number.isFinite(radius) && radius > 0 && radius <= 1000 ? radius : null;
};

export const hasConfiguredCoverage = (sensor) => sensorCoverageRadius(sensor) !== null;

export const filterSceneAssets = (assets, search, filters) => {
  const searchTerm = String(search || '').toLowerCase();
  return assets.filter((asset) => {
    const searchable = `${asset.name || ''} ${asset.device_id || ''} ${asset.device_type || ''} ${asset.kind || ''}`.toLowerCase();
    const status = String(asset.status || 'unknown').toLowerCase();
    const readingStatus = String(asset.state?.reading_status || '').toLowerCase();
    const effectiveStatus = ['warning', 'critical'].includes(readingStatus) ? readingStatus : status;
    const connectivity = ['offline', 'error'].includes(status) ? 'offline' : status === 'unknown' ? 'unknown' : 'online';
    return searchable.includes(searchTerm)
      && (filters.zoneId === 'all' || String(asset.zone_id) === filters.zoneId)
      && (filters.type === 'all' || asset.type === filters.type)
      && (filters.status === 'all' || effectiveStatus === filters.status)
      && (filters.connectivity === 'all' || connectivity === filters.connectivity)
      && (filters.adapter === 'all' || String(asset.adapter_type || 'unknown') === filters.adapter)
      && (filters.controlMode === 'all' || String(asset.control_mode || 'unknown') === filters.controlMode)
      && (filters.spatial === 'all'
        || (filters.spatial === 'inferred' ? asset.position_inferred : !asset.position_inferred))
      && (filters.alerts === 'all'
        || (filters.alerts === 'active' ? ['warning', 'critical'].includes(readingStatus) : !['warning', 'critical'].includes(readingStatus)));
  });
};

export const filterSceneZones = (zones, filters) => zones.filter((zone) => (
  (filters.zoneId === 'all' || String(zone.id) === filters.zoneId)
  && (filters.spatial === 'all'
    || (filters.spatial === 'surveyed' ? zone.spatial_status === 'surveyed' : zone.spatial_status !== 'surveyed'))
));

export const selectDeviceRecommendations = (recommendations, deviceId) => {
  const selectedId = String(deviceId ?? '').trim();
  if (!selectedId || !Array.isArray(recommendations)) return [];
  return recommendations.filter((item) => String(item?.source_device_id ?? '') === selectedId);
};

export const getSceneSource = (asset) => {
  const adapterType = String(asset?.adapter_type || '').toLowerCase();
  if (adapterType === 'simulation' || asset?.simulation_enabled === true) return 'simulated';
  if (['serial', 'mqtt', 'grpc', 'rest', 'local_iot'].includes(adapterType)) return 'configured';
  return 'unknown';
};

export const getDataFreshness = (timestamp, now = Date.now()) => {
  if (!timestamp) return { label: 'Unknown', stale: true, ageMinutes: null };
  const recordedAt = new Date(timestamp).getTime();
  if (!Number.isFinite(recordedAt)) return { label: 'Unknown', stale: true, ageMinutes: null };
  const ageMinutes = Math.max(0, Math.floor((now - recordedAt) / 60000));
  return ageMinutes >= 5
    ? { label: `Stale · ${ageMinutes}m`, stale: true, ageMinutes }
    : { label: ageMinutes === 0 ? 'Fresh · <1m' : `Fresh · ${ageMinutes}m`, stale: false, ageMinutes };
};

export const getCommandUnavailableReason = ({ asset, freshness, safetyStatus, canControlDevices }) => {
  if (!asset || !['robot', 'actuator'].includes(asset.type)) return 'No controllable device is selected.';
  if (!canControlDevices) return 'Device control permission is required.';
  if (String(asset.status || '').toLowerCase() !== 'online') {
    return `Device is ${asset.status || 'unknown'}; commands require an online device.`;
  }
  if (asset.interlocked === true || asset.state?.interlocked === true) {
    return `Device interlock is active${asset.interlock_reason ? `: ${asset.interlock_reason}` : ''}.`;
  }
  if (freshness?.stale) return `Device data is ${freshness.label.toLowerCase()}; commands require fresh data.`;
  if (safetyStatus?.blocked !== false) {
    return safetyStatus?.reason || 'Safety status is not available; commands are disabled.';
  }
  if (asset.control_mode !== 'manual') {
    return `Manual commands require Manual control mode (current: ${asset.control_mode || 'unknown'}).`;
  }
  return null;
};
