import {
  filterSceneAssets,
  filterSceneZones,
  getCommandUnavailableReason,
  getDataFreshness,
  getSceneSource,
  getSimulatedPositionOffset,
  hasConfiguredCoverage,
  hasReportedRoute,
  normalizeRoutePoints,
  resolveSceneAssetPlacement,
  selectDeviceRecommendations,
  sensorCoverageRadius,
} from '../components/3d/sceneData';

describe('scene route and coverage source data', () => {
  it('distinguishes simulated and configured adapters without claiming physical verification', () => {
    expect(getSceneSource({ adapter_type: 'simulation' })).toBe('simulated');
    expect(getSceneSource({ adapter_type: 'Simulation' })).toBe('simulated');
    expect(getSceneSource({ adapter_type: 'serial', commissioned: true, status: 'online' })).toBe('configured');
    expect(getSceneSource({ adapter_type: 'mqtt' })).toBe('configured');
    expect(getSceneSource({ adapter_type: 'unrecognized' })).toBe('unknown');
    expect(getSceneSource({ simulation_enabled: true })).toBe('simulated');
  });

  it('marks missing, invalid, fresh, and stale timestamps without treating unknown as current', () => {
    const now = Date.parse('2026-11-28T12:00:00Z');

    expect(getDataFreshness(null, now)).toEqual({ label: 'Unknown', stale: true, ageMinutes: null });
    expect(getDataFreshness('not-a-timestamp', now)).toEqual({ label: 'Unknown', stale: true, ageMinutes: null });
    expect(getDataFreshness('2026-11-28T11:58:00Z', now)).toEqual({ label: 'Fresh · 2m', stale: false, ageMinutes: 2 });
    expect(getDataFreshness('2026-11-28T11:55:00Z', now)).toEqual({ label: 'Stale · 5m', stale: true, ageMinutes: 5 });
  });

  it('blocks manual commands unless device control, freshness, safety, and manual mode all pass', () => {
    const asset = {
      type: 'robot',
      status: 'online',
      control_mode: 'manual',
      state: {},
    };
    const allowed = {
      asset,
      freshness: { label: 'Fresh · <1m', stale: false },
      safetyStatus: { blocked: false },
      canControlDevices: true,
    };

    expect(getCommandUnavailableReason(allowed)).toBeNull();
    expect(getCommandUnavailableReason({ ...allowed, canControlDevices: false })).toMatch(/permission/i);
    expect(getCommandUnavailableReason({ ...allowed, freshness: { label: 'Stale · 5m', stale: true } })).toMatch(/fresh data/i);
    expect(getCommandUnavailableReason({ ...allowed, safetyStatus: null })).toMatch(/safety status/i);
    expect(getCommandUnavailableReason({ ...allowed, asset: { ...asset, status: 'offline' } })).toMatch(/online device/i);
    expect(getCommandUnavailableReason({ ...allowed, asset: { ...asset, state: { interlocked: true } } })).toMatch(/interlock/i);
    expect(getCommandUnavailableReason({ ...allowed, asset: { ...asset, control_mode: 'automation' } })).toMatch(/Manual control mode/i);
    expect(getCommandUnavailableReason({ ...allowed, asset: { type: 'sensor' } })).toMatch(/No controllable device/i);
  });

  it('shows only recommendations with evidence for the selected asset', () => {
    const recommendations = [
      { recommendation_id: 'selected', source_device_id: 'pump-1' },
      { recommendation_id: 'other', source_device_id: 'pump-2' },
      { recommendation_id: 'system', evidence: [] },
    ];

    expect(selectDeviceRecommendations(recommendations, 'pump-1')).toEqual([recommendations[0]]);
    expect(selectDeviceRecommendations(recommendations, '')).toEqual([]);
    expect(selectDeviceRecommendations(null, 'pump-1')).toEqual([]);
  });

  it('does not treat arbitrary state waypoints as a reported route', () => {
    expect(hasReportedRoute({ state: { waypoints: [[0, 0, 0], [1, 0, 0]] } })).toBe(false);
    expect(normalizeRoutePoints({ state: { route_points: [[0, 0, 0], [1, 0, 0]] } })).toEqual([]);
  });

  it('accepts only explicit route reports with at least two valid points', () => {
    const robot = {
      reported_route: {
        source: 'navigation-controller',
        waypoints: [[0, 1, 2], { x: 3, y: 4, z: 5 }, [100001, 0, 0], [null, 0, 0]],
      },
    };

    expect(hasReportedRoute(robot)).toBe(true);
    expect(normalizeRoutePoints(robot)).toEqual([[0, 1, 2], [3, 4, 5]]);
    expect(hasReportedRoute({ reported_route: { source: ' ', waypoints: [[0, 0, 0], [1, 1, 1]] } })).toBe(false);
    expect(hasReportedRoute({ reported_route: { source: 'controller', waypoints: [[0, 0, 0]] } })).toBe(false);
  });

  it('keeps sensor coverage limited to bounded configured radii', () => {
    expect(sensorCoverageRadius({ state: { coverage_radius_m: 25 } })).toBe(25);
    expect(hasConfiguredCoverage({ state: { coverage_radius_m: 25 } })).toBe(true);
    expect(sensorCoverageRadius({ state: { coverage_radius_m: 0 } })).toBeNull();
    expect(sensorCoverageRadius({ state: { coverage_radius_m: 1001 } })).toBeNull();
    expect(hasConfiguredCoverage({ state: {} })).toBe(false);
  });

  it('places unconfigured devices inside their assigned zone despite stale origin coordinates', () => {
    const placement = resolveSceneAssetPlacement({
      asset: {
        position: { x: 4, y: 1, z: 5 },
        position_configured: false,
        spatial_status: 'inferred',
      },
      zone: { position: [48, 0, -34], size: [36, 8, 24] },
      slot: 0,
      count: 2,
      kind: 'sensor',
    });

    expect(placement.position[0]).toBeGreaterThan(48 - 18);
    expect(placement.position[0]).toBeLessThan(48 + 18);
    expect(placement.position[1]).toBe(2);
    expect(placement.position[2]).toBeGreaterThan(-34 - 12);
    expect(placement.position[2]).toBeLessThan(-34 + 12);
    expect(placement.position_inferred).toBe(true);
  });

  it('applies simulated movement as an offset to inferred zone placement', () => {
    const asset = {
      position: { x: 2, y: 0, z: -3 },
      position_configured: false,
      spatial_status: 'inferred',
      state: {
        simulation: { model: 'robot_point_kinematics_demo' },
        simulation_origin_position: { x: 0, y: 0, z: 0 },
      },
    };

    const placement = resolveSceneAssetPlacement({
      asset,
      zone: { position: [48, 0, -34], size: [36, 8, 24] },
      slot: 0,
      count: 1,
      kind: 'robot',
    });
    const basePlacement = resolveSceneAssetPlacement({
      asset: { ...asset, position: asset.state.simulation_origin_position },
      zone: { position: [48, 0, -34], size: [36, 8, 24] },
      slot: 0,
      count: 1,
      kind: 'robot',
    });

    expect(getSimulatedPositionOffset(asset)).toEqual([2, 0, -3]);
    expect(placement.position).toEqual(basePlacement.position.map((value, index) => value + [2, 0, -3][index]));
    expect(placement.position_inferred).toBe(true);
  });

  it('preserves explicit admin and live robot positions even when provenance is inferred', () => {
    expect(resolveSceneAssetPlacement({
      asset: {
        position: { x: 19, y: 0.8, z: -11 },
        position_configured: true,
        spatial_status: 'inferred',
      },
      zone: { position: [48, 0, -34], size: [36, 8, 24] },
      slot: 0,
      count: 1,
      kind: 'robot',
    })).toEqual({
      position: [19, 0.8, -11],
      position_inferred: true,
    });
  });

  it('keeps explicit origin coordinates when position_configured is true', () => {
    expect(resolveSceneAssetPlacement({
      asset: {
        position: { x: 0, y: 0, z: 0 },
        position_configured: true,
        spatial_status: 'inferred',
      },
      zone: { position: [48, 0, -34], size: [36, 8, 24] },
      slot: 0,
      count: 1,
      kind: 'robot',
    }).position).toEqual([0, 0, 0]);
  });

  it('filters visible assets by search, status, connectivity, and authority', () => {
    const assets = [
      {
        id: 'a',
        type: 'robot',
        name: 'North rover',
        device_id: 'rover-1',
        status: 'online',
        control_mode: 'manual',
        adapter_type: 'simulation',
        zone_id: 3,
        position_inferred: false,
        state: { reading_status: 'normal' },
      },
      {
        id: 'b',
        type: 'sensor',
        name: 'South probe',
        device_id: 'probe-1',
        status: 'online',
        control_mode: 'automation',
        adapter_type: 'mqtt',
        zone_id: 4,
        position_inferred: true,
        state: { reading_status: 'critical' },
      },
      {
        id: 'c',
        type: 'actuator',
        name: 'Offline pump',
        device_id: 'pump-1',
        status: 'offline',
        zone_id: 3,
        position_inferred: true,
        state: {},
      },
    ];
    const filters = {
      zoneId: 'all',
      type: 'all',
      status: 'all',
      connectivity: 'all',
      adapter: 'all',
      controlMode: 'all',
      spatial: 'all',
      alerts: 'all',
    };

    expect(filterSceneAssets(assets, 'NORTH ROVER', filters).map((asset) => asset.id)).toEqual(['a']);
    expect(filterSceneAssets(assets, '', { ...filters, zoneId: '3' }).map((asset) => asset.id)).toEqual(['a', 'c']);
    expect(filterSceneAssets(assets, '', { ...filters, type: 'sensor' }).map((asset) => asset.id)).toEqual(['b']);
    expect(filterSceneAssets(assets, '', { ...filters, status: 'critical' }).map((asset) => asset.id)).toEqual(['b']);
    expect(filterSceneAssets(assets, '', { ...filters, connectivity: 'offline' }).map((asset) => asset.id)).toEqual(['c']);
    expect(filterSceneAssets(assets, '', { ...filters, adapter: 'mqtt' }).map((asset) => asset.id)).toEqual(['b']);
    expect(filterSceneAssets(assets, '', { ...filters, controlMode: 'manual' }).map((asset) => asset.id)).toEqual(['a']);
    expect(filterSceneAssets(assets, '', { ...filters, spatial: 'inferred' }).map((asset) => asset.id)).toEqual(['b', 'c']);
    expect(filterSceneAssets(assets, '', { ...filters, alerts: 'active' }).map((asset) => asset.id)).toEqual(['b']);
  });

  it('filters scene zones by selected zone and surveyed provenance', () => {
    const zones = [
      { id: 3, spatial_status: 'surveyed' },
      { id: 4, spatial_status: 'inferred' },
    ];

    expect(filterSceneZones(zones, { zoneId: '4', spatial: 'all' })).toEqual([zones[1]]);
    expect(filterSceneZones(zones, { zoneId: 'all', spatial: 'surveyed' })).toEqual([zones[0]]);
  });
});
