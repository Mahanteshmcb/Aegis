import { Fragment, useCallback, useEffect, useRef, useState } from 'react';
import dynamic from 'next/dynamic';
import Image from 'next/image';
import Link from 'next/link';
import useCurrentUser from '../hooks/useCurrentUser';
import { getAuthToken, getRefreshToken, setAuthToken, setRefreshToken } from '../utils/auth';
import { refreshAuthToken } from '../utils/api';
import { initializeSocket } from '../utils/socketClient';
import {
  filterSceneAssets,
  filterSceneZones,
  getCommandUnavailableReason,
  getDataFreshness,
  getSceneSource,
  getSimulatedPositionOffset,
  hasConfiguredCoverage,
  hasReportedRoute,
  resolveSceneAssetPlacement,
  selectDeviceRecommendations,
} from '../components/3d/sceneData';

const EstateScene = dynamic(() => import('../components/3d/EstateScene'), {
  ssr: false,
  loading: () => <div className="flex h-full items-center justify-center text-sm text-slate-400">Loading estate scene...</div>,
});
const SceneAssetPreview = dynamic(() => import('../components/3d/SceneAssetPreview'), {
  ssr: false,
  loading: () => <div className="h-24 w-32 rounded bg-slate-900" aria-label="Loading 3D preview" />,
});
const MapContextPanel = dynamic(() => import('../components/3d/MapContextPanel'), {
  ssr: false,
  loading: () => <div className="h-72 rounded border border-slate-800 bg-slate-900 text-center text-xs text-slate-500">Loading map context...</div>,
});

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8001';

const finiteNumber = (value, fallback) => {
  const number = Number(value);
  return Number.isFinite(number) ? number : fallback;
};

function AssetProvenanceLink({ href, label }) {
  if (typeof href !== 'string' || !href.startsWith('https://')) {
    return <span>{label}</span>;
  }
  return <a href={href} target="_blank" rel="noopener noreferrer" className="underline decoration-slate-600 underline-offset-2 hover:text-cyan-200">{label}</a>;
}

const HISTORY_RANGES = {
  '1h': 60 * 60 * 1000,
  '24h': 24 * 60 * 60 * 1000,
  '7d': 7 * 24 * 60 * 60 * 1000,
};

const getExplicitPosition = (value) => {
  const source = value?.position;
  const coordinates = Array.isArray(source)
    ? source
    : source && typeof source === 'object'
      ? [source.x, source.y, source.z]
      : [];
  if (coordinates.length !== 3 || coordinates.some((coordinate) => coordinate === null || coordinate === undefined || !Number.isFinite(Number(coordinate)))) return null;
  return coordinates.map(Number);
};

const normalizeOrientation = (orientation) => {
  const source = orientation && typeof orientation === 'object' ? orientation : {};
  return {
    x: finiteNumber(source.x, 0),
    y: finiteNumber(source.y, 0),
    z: finiteNumber(source.z, 0),
  };
};

const SCENE_STATUS_LEGEND = [
  { key: 'normal', label: 'Normal', color: 'bg-emerald-400' },
  { key: 'warning', label: 'Warning', color: 'bg-amber-400' },
  { key: 'critical', label: 'Critical', color: 'bg-red-500' },
  { key: 'offline', label: 'Offline', color: 'bg-slate-500' },
  { key: 'unknown', label: 'Unknown', color: 'bg-violet-400' },
];

export const getSceneViewportProfile = (width, height) => {
  const safeWidth = finiteNumber(width, 1024);
  const safeHeight = finiteNumber(height, 768);
  if (safeWidth < 768) return { kind: 'compact', width: safeWidth, height: safeHeight, touch_target_min_px: 44 };
  if (safeWidth < 1024) return { kind: 'tablet', width: safeWidth, height: safeHeight, touch_target_min_px: 44 };
  if (safeWidth <= 1280) return { kind: 'desktop-1280', width: safeWidth, height: safeHeight, touch_target_min_px: 32 };
  return { kind: 'desktop-wide', width: safeWidth, height: safeHeight, touch_target_min_px: 32 };
};

export const classifyScenePerformance = (sample) => {
  const fps = Number(sample?.frame_rate_fps);
  const latency = Number(sample?.interaction_latency_ms);
  const belowFpsBudget = Number.isFinite(fps) && fps > 0 && fps < 30;
  const outsideLatencyBudget = Number.isFinite(latency) && latency > 250;
  return {
    low_performance: belowFpsBudget || outsideLatencyBudget,
    below_fps_budget: belowFpsBudget,
    outside_interaction_budget: outsideLatencyBudget,
  };
};

export const OPERATOR_CAMERA_PRESETS = [
  { id: 'geographic', label: 'Geographic overview', shortcut: 'G' },
  { id: 'estate-overview', label: 'Estate overview', shortcut: 'E' },
  { id: 'building-exterior', label: 'Building exterior', shortcut: 'B' },
  { id: 'asset-inspector', label: 'Asset inspector', shortcut: 'A' },
];

export const ACCEPTANCE_VIEWPORT_MATRIX = [
  { id: '1024-desktop', width: 1024, height: 768, profile: 'desktop-1280', touch: false },
  { id: '1280-desktop', width: 1280, height: 720, profile: 'desktop-1280', touch: false },
  { id: '1440-desktop', width: 1440, height: 900, profile: 'desktop-wide', touch: false },
  { id: 'tablet', width: 820, height: 1180, profile: 'tablet', touch: true },
];

const SCENE_MODEL_OPTIONS = {
  sensor: [
    { value: 'procedural', label: 'Automatic type-specific model' },
    { value: 'polyhaven-security-camera-01', label: 'Poly Haven security camera 01 (CC0)' },
    { value: 'polyhaven-security-camera-02', label: 'Poly Haven security camera 02 (CC0)' },
    { value: 'polyhaven-retro-multimeter', label: 'Poly Haven retro multimeter (CC0)' },
  ],
  robot: [
    { value: 'procedural', label: 'Procedural robot marker' },
    { value: 'service-truck', label: 'Service truck (illustrative)' },
    { value: 'utility-vehicle', label: 'Utility vehicle (illustrative)' },
    { value: 'polyhaven-covered-car', label: 'Poly Haven covered car (reviewed)' },
  ],
  actuator: [
    { value: 'procedural', label: 'Automatic type-specific model' },
    { value: 'equipment-crate', label: 'Equipment crate (illustrative)' },
    { value: 'polyhaven-exterior-aircon-unit', label: 'Poly Haven HVAC unit (CC0)' },
    { value: 'polyhaven-portable-generator', label: 'Poly Haven generator (CC0)' },
    { value: 'polyhaven-ceiling-fan', label: 'Poly Haven ceiling fan (CC0)' },
    { value: 'polyhaven-modular-industrial-pipes', label: 'Poly Haven pipe and valve assembly (CC0)' },
  ],
};

const BUILTIN_SCENE_TEMPLATES = [
  { id: 'security-camera', template_type: 'device', name: 'Security camera', category: 'Security', config: { kind: 'sensor', device_type: 'camera', adapter_type: 'simulation', scene_model: 'polyhaven-security-camera-01' } },
  { id: 'environment-sensor', template_type: 'device', name: 'Environment sensor', category: 'Environment', config: { kind: 'sensor', device_type: 'temperature', adapter_type: 'simulation', scene_model: 'procedural' } },
  { id: 'backup-generator', template_type: 'device', name: 'Backup generator', category: 'Power', config: { kind: 'actuator', device_type: 'generator', adapter_type: 'simulation', scene_model: 'polyhaven-portable-generator' } },
  { id: 'air-conditioning-unit', template_type: 'device', name: 'Air-conditioning unit', category: 'Climate', config: { kind: 'actuator', device_type: 'air_conditioner', adapter_type: 'simulation', scene_model: 'polyhaven-exterior-aircon-unit' } },
  { id: 'water-pump', template_type: 'device', name: 'Water pump', category: 'Water', config: { kind: 'actuator', device_type: 'water_pump', adapter_type: 'simulation', scene_model: 'procedural' } },
  { id: 'greenhouse-zone', template_type: 'zone', name: 'Greenhouse zone', category: 'Agriculture', config: { description: 'Inferred greenhouse planning area', location: 'Greenhouse', width: 36, height: 8, depth: 24, spatial_status: 'inferred' } },
  { id: 'equipment-room', template_type: 'zone', name: 'Equipment room', category: 'Building', config: { description: 'Inferred equipment-room planning area', location: 'Building', width: 12, height: 4, depth: 10, spatial_status: 'inferred' } },
];

const getSceneStatus = (asset) => {
  const readingStatus = String(asset?.state?.reading_status || '').toLowerCase();
  if (readingStatus === 'critical') return 'critical';
  if (readingStatus === 'warning') return 'warning';
  const status = String(asset?.status || '').toLowerCase();
  if (['offline', 'error', 'disconnected'].includes(status)) return 'offline';
  if (['online', 'active', 'idle', 'moving', 'charging', 'normal', 'secure'].includes(status)) return 'normal';
  return 'unknown';
};

const normalizePosition = (entity) => {
  const source = entity?.position;
  const position = Array.isArray(source)
    ? { x: source[0], y: source[1], z: source[2] }
    : source && typeof source === 'object'
      ? source
      : {};
  const x = finiteNumber(entity?.x ?? position.x, 0);
  const y = finiteNumber(entity?.y ?? position.y, 1);
  const z = finiteNumber(entity?.z ?? position.z, 0);
  return [x, y, z];
};

const normalizeSize = (size, index = 0) => {
  const fallback = [6 + (index % 3), 2, 6 + (index % 2)];
  const values = Array.isArray(size) ? size : fallback;
  return [0, 1, 2].map((dimension) => finiteNumber(values[dimension], fallback[dimension]));
};

const mapEstateNodeToSceneZone = (node, index) => {
  const position = node.position || {};
  const dimensions = node.dimensions || {};
  const orientation = node.metadata?.orientation || {};
  const colors = { zone: '#6b8f71', building: '#63869c', room: '#a18462', section: '#8a7b9d' };
  return {
    id: `estate-node-${node.id}`,
    estate_node_id: node.id,
    name: node.name,
    description: node.description || '',
    node_type: node.node_type,
    location: node.node_type,
    position: [finiteNumber(position.x, 0), finiteNumber(position.y, 0), finiteNumber(position.z, 0)],
    size: [finiteNumber(dimensions.x, 10), finiteNumber(dimensions.y, 3), finiteNumber(dimensions.z, 10)],
    spatial_status: node.metadata?.spatial_status || 'inferred',
    coordinate_system: node.metadata?.coordinate_system || 'site-local',
    length_unit: node.metadata?.length_unit || 'm',
    hidden: Boolean(node.metadata?.hidden),
    locked: Boolean(node.metadata?.locked),
    canonical_twin_id: node.metadata?.canonical_twin_id
      || node.metadata?.twin_id
      || node.metadata?.robot_id
      || node.metadata?.device_id
      || null,
    scene_asset_id: node.metadata?.scene_asset?.id || null,
    scene_asset_orientation: node.metadata?.scene_asset?.model_orientation || { x: 0, y: 0, z: 0 },
    scene_asset_license: node.metadata?.scene_asset?.license || null,
    updated_at: node.updated_at,
    orientation,
    rotation: ['x', 'y', 'z'].map((axis) => (finiteNumber(orientation[axis], 0) * Math.PI) / 180),
    color: colors[node.node_type] || ['#6b8f71', '#63869c', '#a18462', '#8a7b9d'][index % 4],
  };
};

const getEstateNodeDepth = (node, nodes) => {
  const nodesById = new Map(nodes.map((item) => [item.id, item]));
  let depth = 0;
  let parentId = node.parent_id;
  while (parentId !== null && parentId !== undefined && depth < 8) {
    const parent = nodesById.get(parentId);
    if (!parent) break;
    depth += 1;
    parentId = parent.parent_id;
  }
  return depth;
};

const hasSpatialPosition = (entity) => {
  const position = entity?.position;
  if (entity?.spatial_status === 'surveyed') return Array.isArray(position) || Boolean(position && typeof position === 'object');
  if (entity?.position_configured) return true;
  if (entity?.type === 'zone' && entity?.spatial_position) return true;
  if (Array.isArray(position)) return position.some((value) => finiteNumber(value, 0) !== 0);
  return Boolean(position && ['x', 'y', 'z'].some((axis) => finiteNumber(position[axis], 0) !== 0));
};

const gridPosition = (index, count, spacingX = 48, spacingZ = 34) => {
  const columns = Math.ceil(Math.sqrt(count));
  const rows = Math.ceil(count / columns);
  return [
    (index % columns - (columns - 1) / 2) * spacingX,
    0,
    (Math.floor(index / columns) - (rows - 1) / 2) * spacingZ,
  ];
};

const normalizeEntity = (entity, fallbackType) => {
  const rawType = typeof entity?.type === 'string' ? entity.type.toLowerCase() : '';
  const sensorTypeSet = new Set(['sensor', 'temperature', 'humidity', 'pressure', 'light', 'motion', 'air_quality', 'soil_moisture', 'flow', 'vibration', 'proximity']);
  const zoneTypeSet = new Set(['zone', 'greenhouse', 'warehouse', 'facility', 'building', 'lab', 'room']);

  let type = entity?.type || fallbackType;
  if (sensorTypeSet.has(rawType)) type = 'sensor';
  else if (zoneTypeSet.has(rawType)) type = 'zone';
  else if (entity?.robot_id || rawType === 'robot') type = 'robot';

  const position = normalizePosition(entity);
  const id = entity?.id ?? entity?.robot_id ?? entity?.sensor_id ?? entity?.zone_id ?? `${type}-${Math.random().toString(16).slice(2)}`;

  return {
    ...entity,
    id,
    type,
    name: entity?.name || `${type.charAt(0).toUpperCase()}${type.slice(1)} ${String(id).slice(-4)}`,
    status: entity?.status || 'unknown',
    position,
    x: position[0],
    y: position[1],
    z: position[2],
    orientation: normalizeOrientation(entity?.orientation),
    rotation: ['x', 'y', 'z'].map((axis) => (finiteNumber(entity?.orientation?.[axis], 0) * Math.PI) / 180),
    location: entity?.location || 'Main Estate',
  };
};

const buildUnifiedEstate = (robots = [], sensors = [], zones = [], actuators = []) => {
  const normalizedZones = zones.map((zone, idx) => normalizeEntity({
    ...zone,
    type: 'zone',
    name: zone.name || `Zone ${idx + 1}`,
    size: normalizeSize(zone.size || [36, 8, 24], idx),
    color: zone.color || ['#00a8ff', '#10b981', '#f59e0b', '#a78bfa'][idx % 4],
    position: hasSpatialPosition(zone) ? zone.position : gridPosition(idx, zones.length),
    position_inferred: zone.spatial_status !== 'surveyed',
  }, 'zone'));

  const entries = [
    ...robots.map((asset) => ({ asset, kind: 'robot' })),
    ...sensors.map((asset) => ({ asset, kind: 'sensor' })),
    ...actuators.map((asset) => ({ asset, kind: 'actuator' })),
  ];
  const resolveZone = (asset, index) => normalizedZones.find((candidate) => (
    String(candidate.id) === String(asset.zone_id) || String(candidate.zone_id) === String(asset.zone_id)
  )) || (
    (asset.zone_id === null || asset.zone_id === undefined || asset.zone_id === '')
    && normalizedZones.length
      ? normalizedZones[index % normalizedZones.length]
      : null
  );
  const layoutCounts = new Map();
  entries.forEach(({ asset }, index) => {
    const zone = resolveZone(asset, index);
    const layoutKey = zone ? String(zone.id) : 'estate';
    layoutCounts.set(layoutKey, (layoutCounts.get(layoutKey) || 0) + 1);
  });
  const layoutOffsets = new Map();
  const placedByKind = { robot: [], sensor: [], actuator: [] };

  entries.forEach(({ asset, kind }, index) => {
    const actualZone = normalizedZones.find((candidate) => (
      String(candidate.id) === String(asset.zone_id) || String(candidate.zone_id) === String(asset.zone_id)
    ));
    const layoutZone = actualZone || resolveZone(asset, index);
    const layoutKey = layoutZone ? String(layoutZone.id) : 'estate';
    const slot = layoutOffsets.get(layoutKey) || 0;
    layoutOffsets.set(layoutKey, slot + 1);
    const placement = resolveSceneAssetPlacement({
      asset,
      zone: layoutZone,
      slot,
      count: layoutCounts.get(layoutKey) || 1,
      kind,
    });

    placedByKind[kind].push(normalizeEntity({
      ...asset,
      position: placement.position,
      position_inferred: placement.position_inferred,
      layout_zone_name: !actualZone && layoutZone ? layoutZone.name : undefined,
    }, kind));
  });

  return {
    robots: placedByKind.robot,
    sensors: placedByKind.sensor,
    actuators: placedByKind.actuator,
    zones: normalizedZones,
  };
};

const mapTwinDevice = (device) => {
  const position = normalizePosition(device.position);
  return normalizeEntity({
    ...device,
    id: device.id ?? device.device_id,
    device_id: device.device_id,
    type: device.kind,
    scene_model: device.scene_model || 'procedural',
    robot_id: device.kind === 'robot' ? device.device_id : undefined,
    sensor_id: device.kind === 'sensor' ? device.device_id : undefined,
    sensor_type: device.kind === 'sensor' ? device.device_type : undefined,
    value: device.state?.value,
    persisted_position: position,
    position,
    position_inferred: device.spatial_status !== 'surveyed',
    status: device.status || 'online',
  }, device.kind);
};

const mergeTwinDeviceSnapshot = (devices, snapshot) => {
  const updated = mapTwinDevice(snapshot);
  const existingIndex = devices.findIndex((item) => (
    String(item.id) === String(updated.id) || String(item.device_id) === String(updated.device_id)
  ));
  if (existingIndex < 0) return [...devices, updated];

  return devices.map((existing, index) => {
    if (index !== existingIndex) return existing;
    if (!existing.position_inferred || snapshot.position_configured === true || snapshot.spatial_status === 'surveyed') {
      return { ...existing, ...updated };
    }

    const previousOffset = getSimulatedPositionOffset(existing);
    const nextOffset = getSimulatedPositionOffset(updated);
    const position = existing.position.map((value, axis) => (
      value - previousOffset[axis] + nextOffset[axis]
    ));
    return {
      ...existing,
      ...updated,
      position,
      x: position[0],
      y: position[1],
      z: position[2],
      position_inferred: true,
    };
  });
};

export default function ScenePage() {
  const { user, token } = useCurrentUser();
  const [sceneToken, setSceneToken] = useState(token);
  const [keyboardShortcutsEnabled, setKeyboardShortcutsEnabled] = useState(true);
  const [robots, setRobots] = useState([]);
  const [sensors, setSensors] = useState([]);
  const [actuators, setActuators] = useState([]);
  const [domainResources, setDomainResources] = useState([]);
  const [zones, setZones] = useState([]);
  const [estateOptions, setEstateOptions] = useState([]);
  const [estateBlueprints, setEstateBlueprints] = useState([]);
  const [sceneAssetCatalog, setSceneAssetCatalog] = useState([]);
  const [previewAssetId, setPreviewAssetId] = useState('');
  const [assetCatalogLoading, setAssetCatalogLoading] = useState(false);
  const [assetPlacementName, setAssetPlacementName] = useState('');
  const [assetTwinBindings, setAssetTwinBindings] = useState({});
  const [sceneAssetQuery, setSceneAssetQuery] = useState('');
  const [outlinerQuery, setOutlinerQuery] = useState('');
  const [selectedEstateId, setSelectedEstateId] = useState('');
  const [selectedEstate, setSelectedEstate] = useState(null);
  const [estateNodes, setEstateNodes] = useState([]);
  const [estateCategories, setEstateCategories] = useState([]);
  const [estateBindings, setEstateBindings] = useState([]);
  const [estateCoordinateReference, setEstateCoordinateReference] = useState(null);
  const [estateTemplateId, setEstateTemplateId] = useState('blank');
  const [estateNameDraft, setEstateNameDraft] = useState('');
  const [estateCloneNameDraft, setEstateCloneNameDraft] = useState('');
  const [estateLoading, setEstateLoading] = useState(false);
  const [estateCreating, setEstateCreating] = useState(false);
  const [estateError, setEstateError] = useState('');
  const [sceneView, setSceneView] = useState('operations');
  const [layoutEditMode, setLayoutEditMode] = useState(false);
  const [layoutNodeDraft, setLayoutNodeDraft] = useState({
    x: '', y: '', z: '', width: '', height: '', depth: '',
    rotation_x: '0', rotation_y: '0', rotation_z: '0',
  });
  const sceneViewRef = useRef(sceneView);
  const editorShortcutRef = useRef({});
  sceneViewRef.current = sceneView;
  const [workspacePanel, setWorkspacePanel] = useState('viewport');
  const [selectedEntity, setSelectedEntity] = useState(null);
  const [selectedEstateNodeIds, setSelectedEstateNodeIds] = useState([]);
  const [assetHistory, setAssetHistory] = useState({});
  const [deviceCommandHistory, setDeviceCommandHistory] = useState([]);
  const [commandHistoryLoading, setCommandHistoryLoading] = useState(false);
  const [commandHistoryError, setCommandHistoryError] = useState('');
  const [historyLoading, setHistoryLoading] = useState(false);
  const [cameraMedia, setCameraMedia] = useState([]);
  const [cameraMediaFile, setCameraMediaFile] = useState(null);
  const [mediaUploading, setMediaUploading] = useState(false);
  const [message, setMessage] = useState('');
  const [simulationReadingDraft, setSimulationReadingDraft] = useState({ value: '', unit: '' });
  const [simulationPending, setSimulationPending] = useState(false);
  const [cameraPreset, setCameraPreset] = useState('home');
  const [cameraOrbit, setCameraOrbit] = useState({ azimuth: 0, elevation: 0 });
  const [cameraRevision, setCameraRevision] = useState(0);
  const [cameraFocusTarget, setCameraFocusTarget] = useState(null);
  const [cameraFocusRadius, setCameraFocusRadius] = useState(4);
  const [networkOnline, setNetworkOnline] = useState(() => (
    typeof navigator === 'undefined' ? true : navigator.onLine !== false
  ));
  function selectCameraPreset(preset) {
    setCameraPreset(preset);
    setCameraOrbit({ azimuth: 0, elevation: 0 });
  }
  const [viewportProfile, setViewportProfile] = useState(() => (
    typeof window === 'undefined'
      ? getSceneViewportProfile(1024, 768)
      : getSceneViewportProfile(window.innerWidth, window.innerHeight)
  ));
  const [performanceSample, setPerformanceSample] = useState(() => {
    if (typeof window === 'undefined') return null;
    try {
      const saved = window.sessionStorage.getItem('aegis-phase6f-performance');
      return saved ? JSON.parse(saved) : null;
    } catch {
      return null;
    }
  });
  const handlePerformanceSample = useCallback((sample) => {
    setPerformanceSample((previous) => {
      const next = typeof sample === 'function' ? sample(previous) : sample;
      try {
        window.sessionStorage.setItem('aegis-phase6f-performance', JSON.stringify(next));
      } catch {}
      return next;
    });
  }, []);
  useEffect(() => {
    if (typeof window === 'undefined') return undefined;
    const handleNetworkChange = () => setNetworkOnline(navigator.onLine !== false);
    const handleResize = () => setViewportProfile(
      getSceneViewportProfile(window.innerWidth, window.innerHeight),
    );
    window.addEventListener('online', handleNetworkChange);
    window.addEventListener('offline', handleNetworkChange);
    window.addEventListener('resize', handleResize);
    handleNetworkChange();
    handleResize();
    return () => {
      window.removeEventListener('online', handleNetworkChange);
      window.removeEventListener('offline', handleNetworkChange);
      window.removeEventListener('resize', handleResize);
    };
  }, []);
  const [interactionMode, setInteractionMode] = useState('orbit');
  const [transformMode, setTransformMode] = useState('select');
  const [editMode, setEditMode] = useState(false);
  const [sceneDraft, setSceneDraft] = useState({ transforms: {}, placementPosition: null });
  const [sceneUndo, setSceneUndo] = useState([]);
  const [sceneRedo, setSceneRedo] = useState([]);
  const [transformConflict, setTransformConflict] = useState(false);
  const [placementMode, setPlacementMode] = useState(false);
  const pendingTransforms = sceneDraft.transforms;
  const placementPosition = sceneDraft.placementPosition;
  useEffect(() => {
    if (!selectedEstateId) return undefined;
    const storageKey = `aegis.scene-draft.${selectedEstateId}`;
    const timer = window.setTimeout(() => {
      try {
        window.localStorage.setItem(storageKey, JSON.stringify({
          savedAt: new Date().toISOString(),
          draft: sceneDraft,
        }));
      } catch {
        setMessage('Browser storage is unavailable; unsaved scene changes may not survive a reload.');
      }
    }, 700);
    return () => window.clearTimeout(timer);
  }, [selectedEstateId, sceneDraft]);
  useEffect(() => {
    if (!selectedEstateId || layoutEditMode) return;
    try {
      const stored = window.localStorage.getItem(`aegis.scene-draft.${selectedEstateId}`);
      if (!stored) return;
      const recovered = JSON.parse(stored);
      if (recovered?.draft && Object.keys(recovered.draft.transforms || {}).length) {
        setSceneDraft(recovered.draft);
        setMessage(`Recovered local draft from ${recovered.savedAt || 'an earlier edit'}.`);
      }
    } catch {
      setMessage('Unable to recover a browser-local scene draft.');
    }
  }, [layoutEditMode, selectedEstateId]);
  const [gridSnap, setGridSnap] = useState(1);
  const [zoomLevel, setZoomLevel] = useState(1);
  const [reducedMotion, setReducedMotion] = useState(false);
  const [sceneLayers, setSceneLayers] = useState({
    zones: true,
    labels: true,
    robots: true,
    sensors: true,
    actuators: true,
    connections: false,
    grid: true,
    alerts: true,
    telemetry: false,
    source: true,
    trails: false,
    coverage: false,
    routes: false,
  });
  const [historyRange, setHistoryRange] = useState('24h');
  const [labelDensity, setLabelDensity] = useState('selected');
  const [sceneFilters, setSceneFilters] = useState({
    zoneId: 'all',
    type: 'all',
    status: 'all',
    connectivity: 'all',
    adapter: 'all',
    controlMode: 'all',
    spatial: 'all',
    alerts: 'all',
  });
  const [sceneBookmarks, setSceneBookmarks] = useState([]);
  const [sceneTemplates, setSceneTemplates] = useState([]);
  const [activeSceneTemplateId, setActiveSceneTemplateId] = useState('');
  const [sceneTemplateName, setSceneTemplateName] = useState('');
  const [sceneTemplateCategory, setSceneTemplateCategory] = useState('');
  const [selectedBookmarkId, setSelectedBookmarkId] = useState('');
  const [bookmarkName, setBookmarkName] = useState('');
  const [bookmarksLoading, setBookmarksLoading] = useState(false);
  const [bookmarkSaving, setBookmarkSaving] = useState(false);
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [createKind, setCreateKind] = useState('sensor');
  const [deviceForm, setDeviceForm] = useState({ device_id: '', name: '', device_type: '', zone_id: '', adapter_type: 'simulation', scene_model: 'procedural' });
  const [zoneForm, setZoneForm] = useState({
    name: '', description: '', location: '', x: '', y: '', z: '',
    width: '', height: '', depth: '', spatial_status: 'inferred', coordinate_system: '',
  });
  const [editingSelected, setEditingSelected] = useState(false);
  const [editForm, setEditForm] = useState({ name: '', location: '', kind: '', device_type: '', zone_id: '' });
  const [editFormBaseline, setEditFormBaseline] = useState(null);
  const [propertyConflict, setPropertyConflict] = useState(false);
  const [saving, setSaving] = useState(false);
  const [commandPending, setCommandPending] = useState(false);
  const [commandFeedback, setCommandFeedback] = useState('');
  const [interlockPending, setInterlockPending] = useState(false);
  const [interlockReasonDraft, setInterlockReasonDraft] = useState('');
  const [safetyStatus, setSafetyStatus] = useState(null);
  const [selectedRecommendations, setSelectedRecommendations] = useState([]);
  const [recommendationFeedback, setRecommendationFeedback] = useState({});
  const [recommendationFeedbackError, setRecommendationFeedbackError] = useState('');
  const [recommendationFeedbackPending, setRecommendationFeedbackPending] = useState(false);
  const [recommendationFeedbackConsent, setRecommendationFeedbackConsent] = useState(false);
  const [liveConnected, setLiveConnected] = useState(false);
  const [lastSceneUpdateAt, setLastSceneUpdateAt] = useState(null);
  const [assetSearch, setAssetSearch] = useState('');
  const canManageDevices = user?.permissions?.includes('devices.manage') || ['admin', 'superadmin', 'operator'].includes(String(user?.role || '').toLowerCase());
  const canControlDevices = user?.permissions?.includes('devices.control') || ['admin', 'superadmin', 'operator'].includes(String(user?.role || '').toLowerCase());
  const canManageZones = user?.permissions?.includes('zones.manage') || ['admin', 'superadmin'].includes(String(user?.role || '').toLowerCase());
  const canReadAudit = user?.permissions?.includes('audit.read') || ['admin', 'superadmin', 'auditor'].includes(String(user?.role || '').toLowerCase());
  const layoutPreview = sceneView === 'layout';
  const sceneEditActive = layoutPreview ? layoutEditMode : editMode;

  const fetchEstateApi = useCallback(async (path, options = {}) => {
    let activeToken = sceneToken || token || getAuthToken();
    if (!activeToken) throw new Error('Sign in to manage estate layouts.');
    const request = (bearerToken) => fetch(`${API_URL}${path}`, {
      ...options,
      headers: { ...options.headers, Authorization: `Bearer ${bearerToken}` },
    });
    let response = await request(activeToken);
    if (response.status === 401) {
      const refreshToken = getRefreshToken();
      if (!refreshToken) throw new Error('Session expired. Sign in again to manage estate layouts.');
      const refreshed = await refreshAuthToken(refreshToken);
      activeToken = refreshed.access_token;
      setAuthToken(refreshed.access_token);
      setRefreshToken(refreshed.refresh_token);
      setSceneToken(refreshed.access_token);
      response = await request(activeToken);
    }
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
      const error = new Error(result.detail || 'Estate layout request failed.');
      error.status = response.status;
      throw error;
    }
    return result;
  }, [sceneToken, token]);

  const refreshEstateOptions = useCallback(async () => {
    try {
      const [estates, blueprints] = await Promise.all([
        fetchEstateApi('/api/v1/estate-layout'),
        fetchEstateApi('/api/v1/estate-layout/templates'),
      ]);
      setEstateOptions(Array.isArray(estates) ? estates : []);
      setEstateBlueprints(Array.isArray(blueprints) ? blueprints : []);
      setEstateError('');
    } catch (error) {
      setEstateError(error.message || 'Unable to load site layouts.');
    }
  }, [fetchEstateApi]);

  useEffect(() => {
    if (sceneToken || token) refreshEstateOptions();
  }, [refreshEstateOptions, sceneToken, token]);

  useEffect(() => {
    if (!sceneToken && !token) return undefined;
    let cancelled = false;
    fetchEstateApi('/api/v1/scene/templates')
      .then((result) => {
        if (!cancelled) setSceneTemplates(Array.isArray(result) ? result : []);
      })
      .catch((error) => {
        if (!cancelled) setMessage(error.message || 'Unable to load scene templates.');
      });
    return () => { cancelled = true; };
  }, [fetchEstateApi, sceneToken, token]);

  useEffect(() => {
    if (!sceneToken && !token) return undefined;
    let cancelled = false;
    setAssetCatalogLoading(true);
    fetchEstateApi('/api/v1/estate-layout/assets')
      .then((result) => {
        if (!cancelled) {
          const assets = Array.isArray(result.assets) ? result.assets : [];
          setSceneAssetCatalog(assets);
          setPreviewAssetId((current) => (
            current && assets.some((asset) => asset.id === current)
              ? current
              : assets.find((asset) => asset.review_status === 'license-reviewed')?.id || ''
          ));
        }
      })
      .catch((error) => {
        if (!cancelled) setEstateError(error.message || 'Unable to load the scene asset catalog.');
      })
      .finally(() => {
        if (!cancelled) setAssetCatalogLoading(false);
      });
    return () => { cancelled = true; };
  }, [fetchEstateApi, sceneToken, token]);

  useEffect(() => {
    if (!selectedEstateId) {
      setSelectedEstate(null);
      setEstateNodes([]);
      setEstateCoordinateReference(null);
      return undefined;
    }
    let cancelled = false;
    setEstateLoading(true);
    Promise.all([
      fetchEstateApi(`/api/v1/estate-layout/${selectedEstateId}/tree`),
      fetchEstateApi(`/api/v1/estate-layout/${selectedEstateId}/categories`),
      fetchEstateApi(`/api/v1/estate-layout/${selectedEstateId}/operational-bindings`).catch(() => ({ bindings: [] })),
      fetchEstateApi(`/api/v1/estate-layout/${selectedEstateId}/coordinate-reference`).catch(() => ({ coordinate_reference: null })),
    ])
      .then(([tree, categoryData, bindingData, coordinateData]) => {
        if (cancelled) return;
        setSelectedEstate(tree.estate);
        setEstateNodes(Array.isArray(tree.nodes) ? tree.nodes : []);
        setEstateCategories(Array.isArray(categoryData.categories) ? categoryData.categories : []);
        setEstateBindings(Array.isArray(bindingData.bindings) ? bindingData.bindings : []);
        setEstateCoordinateReference(coordinateData.coordinate_reference || null);
        setEstateError('');
      })
      .catch((error) => {
        if (cancelled) return;
        setSelectedEstate(null);
        setEstateNodes([]);
        setEstateCategories([]);
        setEstateCoordinateReference(null);
        setEstateError(error.message || 'Unable to load this site layout.');
      })
      .finally(() => {
        if (!cancelled) setEstateLoading(false);
      });
    return () => { cancelled = true; };
  }, [fetchEstateApi, selectedEstateId]);

  async function cloneSelectedEstate() {
    if (!selectedEstateId || estateCreating || editMode || layoutEditMode) return;
    if (!canManageZones) {
      setEstateError('Zone-management permission is required to clone a site layout.');
      return;
    }
    const name = estateCloneNameDraft.trim() || `${selectedEstate?.name || 'Site'} Copy`;
    if (!name.trim()) {
      setEstateError('Cloned site names must contain 1 to 255 non-whitespace characters.');
      return;
    }
    setEstateCreating(true);
    setEstateError('');
    try {
      const tree = await fetchEstateApi(`/api/v1/estate-layout/${selectedEstateId}/clone`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: name.trim() }),
      });
      setEstateOptions((previous) => [tree.estate, ...previous.filter((estate) => estate.id !== tree.estate.id)]);
      setSelectedEstateId(String(tree.estate.id));
      setSelectedEstate(tree.estate);
      setEstateNodes(Array.isArray(tree.nodes) ? tree.nodes : []);
      setEstateCloneNameDraft('');
      setSelectedEntity(null);
      setSceneView('layout');
      selectCameraPreset('home');
      setCameraRevision((revision) => revision + 1);
      setMessage(`Cloned site layout as "${tree.estate.name}".`);
    } catch (error) {
      setEstateError(error.message || 'Unable to clone the site layout.');
    } finally {
      setEstateCreating(false);
    }
  }

  async function createEstateFromBlueprint(event) {
    event.preventDefault();
    if (estateCreating || !estateTemplateId) return;
    if (editMode || layoutEditMode) {
      setEstateError('Exit operational edit mode before creating a site layout.');
      return;
    }
    setEstateCreating(true);
    setEstateError('');
    try {
      const payload = estateNameDraft.trim() ? { name: estateNameDraft.trim() } : {};
      const tree = await fetchEstateApi(
        `/api/v1/estate-layout/templates/${estateTemplateId}/instantiate`,
        { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) },
      );
      setEstateOptions((previous) => [tree.estate, ...previous.filter((estate) => estate.id !== tree.estate.id)]);
      setSelectedEstateId(String(tree.estate.id));
      setSelectedEstate(tree.estate);
      setEstateNodes(Array.isArray(tree.nodes) ? tree.nodes : []);
      setSceneView('layout');
      setSelectedEntity(null);
      setEstateNameDraft('');
      selectCameraPreset('home');
      setCameraRevision((revision) => revision + 1);
      setMessage('Site layout created. Geometry is an inferred planning blueprint; no operational assets or survey coordinates are attached.');
    } catch (error) {
      setEstateError(error.message || 'Unable to create the site layout.');
    } finally {
      setEstateCreating(false);
    }
  }

  const fitScene = useCallback(() => {
    selectCameraPreset('home');
    setZoomLevel(1);
    setInteractionMode('orbit');
    setCameraFocusTarget(null);
    setCameraRevision((revision) => revision + 1);
  }, []);

  function toggleEditMode() {
    if (!editMode) {
      setEditMode(true);
      return;
    }
    if ((selectedPropertyDirty || showCreateForm || Object.keys(pendingTransforms).length || placementPosition)
      && !window.confirm('Discard unsaved scene changes and leave edit mode?')) return;
    setEditMode(false);
    setTransformMode('select');
    setEditingSelected(false);
    setEditFormBaseline(null);
    setPropertyConflict(false);
    setShowCreateForm(false);
    setSceneDraft({ transforms: {}, placementPosition: null });
    setSceneUndo([]);
    setSceneRedo([]);
    setTransformConflict(false);
    setPlacementMode(false);
  }

  function changeSceneView(nextView) {
    if (editMode || layoutEditMode) {
      setMessage('Finish or exit the current scene edit mode before switching views.');
      return;
    }
    if (nextView === 'layout' && !selectedEstateId) return;
    setSceneView(nextView);
    setSelectedEntity(null);
    setMessage('');
    setSceneFilters((previous) => ({ ...previous, zoneId: 'all', spatial: 'all' }));
    setTransformMode('select');
    selectCameraPreset('home');
    setCameraFocusTarget(null);
    setCameraRevision((revision) => revision + 1);
  }

  function selectOutlinerEntity(entity, event) {
    if (layoutPreview) {
      const index = estateNodes.findIndex((node) => String(node.id) === String(entity.estate_node_id));
      if (index >= 0) {
        selectLayoutNode(estateNodes[index], index, event);
        activateWorkspacePanel('properties');
      }
      return;
    }
    if (selectedEntity?.type === entity.type && String(selectedEntity?.id) === String(entity.id)) {
      activateWorkspacePanel('properties');
      return;
    }
    if (!confirmLeaveSelectedEditor()) return;
    setSelectedEntity(normalizeEntity(entity, entity.type));
    activateWorkspacePanel('properties');
    setCameraFocusTarget(normalizePosition(entity));
    const dimensions = normalizeSize(entity);
    setCameraFocusRadius(entity.type === 'zone'
      ? Math.max(Math.hypot(dimensions[0] / 2, dimensions[1] / 2, dimensions[2] / 2), 3)
      : 4);
    setCameraRevision((revision) => revision + 1);
  }

  function activateWorkspacePanel(panel) {
    setWorkspacePanel(panel);
    if (panel === 'properties') {
      document.getElementById('scene-workspace-tab-properties')?.focus();
    }
  }

  function openSelectedProperties() {
    if (editingSelected) return;
    if (!sceneEditActive) setEditMode(true);
    beginEditSelected();
    const properties = document.getElementById('scene-properties');
    if (typeof properties?.scrollIntoView === 'function') {
      properties.scrollIntoView({ behavior: reducedMotion ? 'auto' : 'smooth', block: 'nearest' });
    }
  }

  function confirmLeaveSelectedEditor() {
    if (selectedPropertyDirty && !window.confirm('Discard unsaved property changes and select another object?')) {
      return false;
    }
    setEditingSelected(false);
    setEditFormBaseline(null);
    setPropertyConflict(false);
    return true;
  }

  function cancelSelectedProperties() {
    if (selectedPropertyDirty && !window.confirm('Discard unsaved property changes?')) return;
    setEditingSelected(false);
    setEditFormBaseline(null);
    setPropertyConflict(false);
  }

  function toggleLayoutEditMode() {
    if (!layoutPreview || !canManageZones) return;
    if (layoutEditMode && Object.keys(pendingTransforms).length) {
      if (!window.confirm('Discard unsaved layout transforms and exit layout edit mode?')) return;
      setSceneDraft((previous) => ({ ...previous, transforms: {} }));
      setSceneUndo([]);
      setSceneRedo([]);
      setTransformConflict(false);
    }
    setLayoutEditMode((active) => !active);
    setTransformMode('select');
    setSelectedEntity(null);
    setSelectedEstateNodeIds([]);
  }

  function selectLayoutNode(node, index, event) {
    const sceneNode = mapEstateNodeToSceneZone(node, index);
    const position = node.position || {};
    const dimensions = node.dimensions || {};
    const orientation = node.metadata?.orientation || {};
    const nodeId = String(node.id);
    if (event?.ctrlKey || event?.metaKey) {
      setSelectedEstateNodeIds((previous) => {
        const isSelected = previous.includes(nodeId);
        const next = isSelected ? previous.filter((id) => id !== nodeId) : [...previous, nodeId];
        if (next.length === 0) {
          setSelectedEntity(null);
        } else if (!isSelected) {
          setSelectedEntity(normalizeEntity(sceneNode, 'zone'));
        } else if (String(selectedEntity?.estate_node_id) === nodeId) {
          const fallback = estateNodes.find((item) => next.includes(String(item.id)));
          setSelectedEntity(fallback ? normalizeEntity(mapEstateNodeToSceneZone(fallback, estateNodes.indexOf(fallback)), 'zone') : null);
        }
        return next;
      });
    } else if (event?.shiftKey && selectedEstateNodeIds.length) {
      const anchorId = String(selectedEstateNodeIds[0]);
      const anchorIndex = estateNodes.findIndex((item) => String(item.id) === anchorId);
      const from = Math.min(anchorIndex, index);
      const to = Math.max(anchorIndex, index);
      setSelectedEstateNodeIds(estateNodes.slice(from, to + 1).map((item) => String(item.id)));
      setSelectedEntity(normalizeEntity(sceneNode, 'zone'));
    } else {
      setSelectedEstateNodeIds([nodeId]);
      setSelectedEntity(normalizeEntity(sceneNode, 'zone'));
    }
    setLayoutNodeDraft({
      x: String(finiteNumber(position.x, 0)),
      y: String(finiteNumber(position.y, 0)),
      z: String(finiteNumber(position.z, 0)),
      width: String(finiteNumber(dimensions.x, 10)),
      height: String(finiteNumber(dimensions.y, 3)),
      depth: String(finiteNumber(dimensions.z, 10)),
      rotation_x: String(finiteNumber(orientation.x, 0)),
      rotation_y: String(finiteNumber(orientation.y, 0)),
      rotation_z: String(finiteNumber(orientation.z, 0)),
    });
    setCameraFocusTarget(sceneNode.position);
    setCameraFocusRadius(Math.max(...sceneNode.size) / 2);
    setCameraRevision((revision) => revision + 1);
  }

  async function refreshEstateTree(message) {
    if (!selectedEstateId) return;
    try {
      const [tree, categoryData, bindingData, coordinateData] = await Promise.all([
        fetchEstateApi(`/api/v1/estate-layout/${selectedEstateId}/tree`),
        fetchEstateApi(`/api/v1/estate-layout/${selectedEstateId}/categories`),
        fetchEstateApi(`/api/v1/estate-layout/${selectedEstateId}/operational-bindings`).catch(() => ({ bindings: [] })),
        fetchEstateApi(`/api/v1/estate-layout/${selectedEstateId}/coordinate-reference`).catch(() => ({ coordinate_reference: null })),
      ]);
      setSelectedEstate(tree.estate);
      setEstateNodes(Array.isArray(tree.nodes) ? tree.nodes : []);
      setEstateCategories(Array.isArray(categoryData.categories) ? categoryData.categories : []);
      setEstateBindings(Array.isArray(bindingData.bindings) ? bindingData.bindings : []);
      setEstateCoordinateReference(coordinateData.coordinate_reference || null);
      setSelectedEntity(null);
      setSelectedEstateNodeIds([]);
      setEstateError('');
      if (message) setMessage(message);
    } catch (error) {
      setEstateError(error.message || 'Unable to refresh the site hierarchy.');
    }
  }

  async function addCatalogAsset(asset) {
    if (!selectedEstateId || !layoutEditMode || !canManageZones || asset.review_status !== 'license-reviewed') return;
    const landscapeIndex = estateNodes.filter((node) => node.node_type === 'landscape').length;
    const equipmentIndex = estateNodes.filter((node) => ['equipment', 'sensor', 'vehicle'].includes(node.node_type)).length;
    const requiresTwin = !['building', 'landscape'].includes(asset.category);
    const canonicalTwinId = assetTwinBindings[asset.id];
    if (requiresTwin && !canonicalTwinId) return;
    setSaving(true);
    setEstateError('');
    try {
      await fetchEstateApi(
        `/api/v1/estate-layout/${selectedEstateId}/assets/${encodeURIComponent(asset.id)}/instances`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            asset_id: asset.id,
            ...(requiresTwin ? { canonical_twin_id: canonicalTwinId } : {}),
            name: assetPlacementName.trim() || asset.name,
            position: asset.category === 'landscape'
              ? { x: 42 + (landscapeIndex * 8), y: 0, z: 24 }
              : { x: -35 + (equipmentIndex * 8), y: 0, z: asset.category === 'building' ? 6 : 15 },
            dimensions: asset.dimensions_m,
          }),
        },
      );
      await refreshEstateTree(`${asset.name} added as an inferred site-layout asset.`);
      setAssetPlacementName('');
      setSceneView('layout');
    } catch (error) {
      setEstateError(error.message || `Unable to add ${asset.name}.`);
    } finally {
      setSaving(false);
    }
  }

  async function renameSelectedEstateNode() {
    if (!layoutEditMode || !liveSelectedEntity?.estate_node_id) return;
    const currentNode = estateNodes.find((node) => String(node.id) === String(liveSelectedEntity.estate_node_id));
    if (!currentNode) return;
    const name = window.prompt('Rename hierarchy node', currentNode.name);
    if (name === null) return;
    if (!name.trim()) {
      setEstateError('Hierarchy node names must contain 1 to 255 non-whitespace characters.');
      return;
    }
    setSaving(true);
    try {
      await fetchEstateApi(`/api/v1/estate-layout/nodes/${currentNode.id}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: name.trim(), expected_updated_at: currentNode.updated_at }),
      });
      await refreshEstateTree(`Renamed hierarchy node to "${name.trim()}".`);
    } catch (error) {
      setEstateError(error.message || 'Unable to rename hierarchy node.');
    } finally {
      setSaving(false);
    }
  }

  async function duplicateSelectedEstateNode() {
    if (!layoutEditMode || !liveSelectedEntity?.estate_node_id || !selectedEstateId) return;
    const currentNode = estateNodes.find((node) => String(node.id) === String(liveSelectedEntity.estate_node_id));
    if (!currentNode) return;
    setSaving(true);
    try {
      const position = currentNode.position || {};
      await fetchEstateApi(`/api/v1/estate-layout/${selectedEstateId}/nodes`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          node_type: currentNode.node_type,
          name: `${currentNode.name} Copy`,
          parent_id: currentNode.parent_id,
          description: currentNode.description,
          position: { x: finiteNumber(position.x, 0) + 2, y: finiteNumber(position.y, 0), z: finiteNumber(position.z, 0) },
          dimensions: currentNode.dimensions || { x: 10, y: 3, z: 10 },
          metadata: { ...(currentNode.node_metadata || {}) },
        }),
      });
      await refreshEstateTree(`Duplicated "${currentNode.name}".`);
    } catch (error) {
      setEstateError(error.message || 'Unable to duplicate hierarchy node.');
    } finally {
      setSaving(false);
    }
  }

  async function deleteSelectedEstateNode() {
    if (!layoutEditMode || !liveSelectedEntity?.estate_node_id) return;
    const currentNode = estateNodes.find((node) => String(node.id) === String(liveSelectedEntity.estate_node_id));
    if (!currentNode) return;
    if (!window.confirm(`Delete hierarchy node "${currentNode.name}"? Child nodes must be deleted or moved first.`)) return;
    setSaving(true);
    try {
      await fetchEstateApi(`/api/v1/estate-layout/nodes/${currentNode.id}`, { method: 'DELETE' });
      await refreshEstateTree(`Deleted hierarchy node "${currentNode.name}".`);
    } catch (error) {
      setEstateError(error.message || 'Unable to delete hierarchy node.');
    } finally {
      setSaving(false);
    }
  }

  async function toggleSelectedEstateNodeVisibility() {
    if (!layoutEditMode || !liveSelectedEntity?.estate_node_id) return;
    const currentNode = estateNodes.find((node) => String(node.id) === String(liveSelectedEntity.estate_node_id));
    if (!currentNode) return;
    const hidden = !Boolean(currentNode.node_metadata?.hidden);
    setSaving(true);
    try {
      await fetchEstateApi(`/api/v1/estate-layout/nodes/${currentNode.id}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          expected_updated_at: currentNode.updated_at,
          metadata: { ...(currentNode.node_metadata || {}), hidden },
        }),
      });
      await refreshEstateTree(hidden ? 'Hierarchy node hidden in the scene.' : 'Hierarchy node restored in the scene.');
    } catch (error) {
      setEstateError(error.message || 'Unable to update hierarchy node visibility.');
    } finally {
      setSaving(false);
    }
  }

  async function toggleSelectedEstateNodeLock() {
    if (!layoutEditMode || !liveSelectedEntity?.estate_node_id) return;
    const currentNode = estateNodes.find((node) => String(node.id) === String(liveSelectedEntity.estate_node_id));
    if (!currentNode) return;
    const locked = !Boolean(currentNode.node_metadata?.locked);
    setSaving(true);
    try {
      await fetchEstateApi(`/api/v1/estate-layout/nodes/${currentNode.id}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          expected_updated_at: currentNode.updated_at,
          metadata: { ...(currentNode.node_metadata || {}), locked },
        }),
      });
      await refreshEstateTree(locked ? 'Hierarchy node locked.' : 'Hierarchy node unlocked.');
    } catch (error) {
      setEstateError(error.message || 'Unable to update hierarchy node lock.');
    } finally {
      setSaving(false);
    }
  }

  function stageLayoutNodeTransform(event) {
    event.preventDefault();
    if (!layoutEditMode || !liveSelectedEntity?.estate_node_id) return;
    const position = [layoutNodeDraft.x, layoutNodeDraft.y, layoutNodeDraft.z].map(Number);
    const dimensions = [layoutNodeDraft.width, layoutNodeDraft.height, layoutNodeDraft.depth].map(Number);
    const orientation = [layoutNodeDraft.rotation_x, layoutNodeDraft.rotation_y, layoutNodeDraft.rotation_z].map(Number);
    if (position.some((value) => !Number.isFinite(value) || Math.abs(value) > 1_000_000)
      || dimensions.some((value) => !Number.isFinite(value) || value <= 0 || value > 1_000_000)
      || orientation.some((value) => !Number.isFinite(value) || Math.abs(value) > 36_000)) {
      setMessage('Enter finite coordinates and rotations and positive dimensions within the supported limits.');
      return;
    }
    stageSceneTransform(liveSelectedEntity, {
      position: { x: position[0], y: position[1], z: position[2] },
      orientation: { x: orientation[0], y: orientation[1], z: orientation[2] },
      dimensions: { width: dimensions[0], height: dimensions[1], depth: dimensions[2] },
    });
  }

  function stageSceneTransform(entity, transform) {
    if (entity.locked) {
      setMessage(`${entity.name || 'Object'} is locked. Unlock it before editing.`);
      return;
    }
    const binding = entity.estate_node_id
      ? estateBindings.find((item) => String(item.estate_node_id) === String(entity.estate_node_id))
      : null;
    if (entity.canonical_twin_id && (
      !canManageDevices
      || binding?.state !== 'bound'
      || !binding.last_updated
    )) {
      setMessage(!canManageDevices
        ? 'Device-management permission is required to move a hierarchy object linked to an operational twin.'
        : 'The linked canonical twin is unavailable or stale. Refresh site bindings before moving this object.');
      return;
    }
    const key = `${entity.type}:${entity.id}`;
  setMessage('');
    setSceneUndo((previous) => [...previous.slice(-99), sceneDraft]);
    setSceneRedo([]);
    setSceneDraft((previous) => ({
      ...previous,
      transforms: {
        ...previous.transforms,
      [key]: {
        ...transform,
        expectedUpdatedAt: entity.type === 'zone' ? entity.updated_at : entity.last_updated,
        ...(entity.estate_node_id ? {
          expectedCanonicalTwinUpdatedAt: binding?.last_updated || null,
          coordinateSystem: entity.coordinate_system || 'site-local',
          lengthUnit: entity.length_unit || 'm',
          spatialStatus: 'inferred',
        } : {}),
      },
      },
    }));
    setTransformConflict(false);
    setMessage(`${entity.name || 'Object'} has unsaved scene changes.`);
  }

  function undoSceneTransform() {
    if (!sceneUndo.length) return;
    setSceneRedo((previous) => [...previous, sceneDraft]);
    const restored = sceneUndo[sceneUndo.length - 1];
    setSceneDraft(restored);
    if (sceneDraft.placementPosition || restored.placementPosition) {
      setZoneForm((previous) => ({
        ...previous,
        x: restored.placementPosition ? String(restored.placementPosition.x) : '',
        y: restored.placementPosition ? String(restored.placementPosition.y) : '',
        z: restored.placementPosition ? String(restored.placementPosition.z) : '',
      }));
    }
    setSceneUndo((previous) => previous.slice(0, -1));
    setTransformConflict(false);
  }

  function redoSceneTransform() {
    if (!sceneRedo.length) return;
    setSceneUndo((previous) => [...previous.slice(-99), sceneDraft]);
    const restored = sceneRedo[sceneRedo.length - 1];
    setSceneDraft(restored);
    if (restored.placementPosition) {
      setZoneForm((previous) => ({
        ...previous,
        x: String(restored.placementPosition.x),
        y: String(restored.placementPosition.y),
        z: String(restored.placementPosition.z),
      }));
    }
    setSceneRedo((previous) => previous.slice(0, -1));
    setTransformConflict(false);
  }

  function discardSceneTransforms() {
    setSceneDraft((previous) => ({ ...previous, transforms: {} }));
    setSceneUndo([]);
    setSceneRedo([]);
    setTransformConflict(false);
    setMessage('Unsaved scene transforms discarded.');
  }

  function placeAtViewportPoint(point) {
    const snap = Number(gridSnap) > 0 ? Number(gridSnap) : 1;
    const position = {
      x: Math.round(point.x / snap) * snap,
      y: createKind === 'zone' ? 0 : createKind === 'sensor' ? 2 : 1,
      z: Math.round(point.z / snap) * snap,
    };
    setSceneUndo((previous) => [...previous.slice(-99), sceneDraft]);
    setSceneRedo([]);
    setSceneDraft((previous) => ({ ...previous, placementPosition: position }));
    setZoneForm((previous) => ({
      ...previous,
      x: String(position.x),
      y: String(position.y),
      z: String(position.z),
      width: previous.width || '10',
      height: previous.height || '4',
      depth: previous.depth || '10',
    }));
    setPlacementMode(false);
    setMessage(`Draft ${createKind} position set to (${position.x}, ${position.y}, ${position.z}) m (inferred).`);
  }

  useEffect(() => {
    if (transformMode === 'scale' && selectedEntity?.type !== 'zone') {
      setTransformMode('select');
    }
  }, [selectedEntity?.type, transformMode]);

  useEffect(() => {
    if (token) setSceneToken(token);
  }, [token]);

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return undefined;
    const mediaQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
    const update = () => setReducedMotion(mediaQuery.matches);
    update();
    if (typeof mediaQuery.addEventListener === 'function') {
      mediaQuery.addEventListener('change', update);
      return () => mediaQuery.removeEventListener('change', update);
    }
    mediaQuery.addListener(update);
    return () => mediaQuery.removeListener(update);
  }, []);

  const loadSceneBookmarks = useCallback(async () => {
    const activeToken = sceneToken || token || getAuthToken();
    if (!activeToken) return;
    setBookmarksLoading(true);
    try {
      const response = await fetch(`${API_URL}/api/v1/scene/bookmarks`, {
        headers: { Authorization: `Bearer ${activeToken}` },
      });
      const result = await response.json().catch(() => []);
      if (!response.ok) throw new Error(result.detail || 'Unable to load saved scene views.');
      if (!Array.isArray(result)) throw new Error('Saved scene views response is invalid.');
      setSceneBookmarks(result);
    } catch (error) {
      setMessage(error.message || 'Unable to load saved scene views.');
    } finally {
      setBookmarksLoading(false);
    }
  }, [sceneToken, token]);

  useEffect(() => {
    loadSceneBookmarks();
  }, [loadSceneBookmarks]);

  function currentSceneViewState() {
    return {
      camera_preset: cameraPreset,
      camera_orbit: cameraOrbit,
      zoom_level: zoomLevel,
      interaction_mode: interactionMode,
      label_density: labelDensity,
      layers: sceneLayers,
      filters: sceneFilters,
    };
  }

  function applySceneBookmark(bookmarkId) {
    setSelectedBookmarkId(bookmarkId);
    const bookmark = sceneBookmarks.find((item) => String(item.id) === bookmarkId);
    if (!bookmark) return;
    const view = bookmark.view_state;
    selectCameraPreset(view.camera_preset);
    setCameraOrbit({
      azimuth: Number.isFinite(view.camera_orbit?.azimuth) ? view.camera_orbit.azimuth : 0,
      elevation: Number.isFinite(view.camera_orbit?.elevation) ? view.camera_orbit.elevation : 0,
    });
    setCameraFocusTarget(null);
    setZoomLevel(view.zoom_level);
    setInteractionMode(view.interaction_mode);
    setLabelDensity(view.label_density);
    setSceneLayers((previous) => ({ ...previous, ...view.layers }));
    setSceneFilters((previous) => ({ ...previous, ...view.filters }));
    setBookmarkName(bookmark.name);
    setCameraRevision((revision) => revision + 1);
    setMessage(`Loaded saved view "${bookmark.name}".`);
  }

  async function saveSceneBookmark(updateSelected = false) {
    const activeToken = sceneToken || token || getAuthToken();
    const name = bookmarkName.trim();
    if (!activeToken || !name) {
      setMessage(!activeToken ? 'Sign in to save scene views.' : 'Enter a name for the saved view.');
      return;
    }
    const selectedBookmark = sceneBookmarks.find((item) => String(item.id) === selectedBookmarkId);
    if (updateSelected && !selectedBookmark) {
      setMessage('Select a saved view before updating it.');
      return;
    }
    setBookmarkSaving(true);
    setMessage('');
    try {
      const response = await fetch(
        `${API_URL}/api/v1/scene/bookmarks${updateSelected ? `/${selectedBookmark.id}` : ''}`,
        {
          method: updateSelected ? 'PUT' : 'POST',
          headers: {
            Authorization: `Bearer ${activeToken}`,
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({ name, view_state: currentSceneViewState() }),
        },
      );
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.detail || 'Unable to save scene view.');
      setSceneBookmarks((previous) => {
        const remaining = previous.filter((item) => item.id !== result.id);
        return [...remaining, result].sort((a, b) => a.name.localeCompare(b.name));
      });
      setSelectedBookmarkId(String(result.id));
      setBookmarkName(result.name);
      setMessage(`Saved view "${result.name}".`);
    } catch (error) {
      setMessage(error.message || 'Unable to save scene view.');
    } finally {
      setBookmarkSaving(false);
    }
  }

  async function deleteSceneBookmark() {
    const activeToken = sceneToken || token || getAuthToken();
    const selectedBookmark = sceneBookmarks.find((item) => String(item.id) === selectedBookmarkId);
    if (!activeToken || !selectedBookmark) return;
    if (!window.confirm(`Delete saved view "${selectedBookmark.name}"?`)) return;
    setBookmarkSaving(true);
    setMessage('');
    try {
      const response = await fetch(`${API_URL}/api/v1/scene/bookmarks/${selectedBookmark.id}`, {
        method: 'DELETE',
        headers: { Authorization: `Bearer ${activeToken}` },
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.detail || 'Unable to delete saved scene view.');
      setSceneBookmarks((previous) => previous.filter((item) => item.id !== selectedBookmark.id));
      setSelectedBookmarkId('');
      setBookmarkName('');
      setMessage(`Deleted view "${selectedBookmark.name}".`);
    } catch (error) {
      setMessage(error.message || 'Unable to delete saved scene view.');
    } finally {
      setBookmarkSaving(false);
    }
  }

  const refreshSceneData = useCallback(async () => {
    let activeToken = sceneToken || token || getAuthToken();
    if (!activeToken) {
      setMessage('Sign in to load the tenant digital twin.');
      return;
    }
    const fetchSnapshot = (bearerToken) => Promise.all([
      fetch(`${API_URL}/api/v1/digital-twin/devices`, { headers: { Authorization: `Bearer ${bearerToken}` } }),
      fetch(`${API_URL}/api/v1/zones`, { headers: { Authorization: `Bearer ${bearerToken}` } }),
      fetch(`${API_URL}/api/v1/water/collection`, { headers: { Authorization: `Bearer ${bearerToken}` } }),
      fetch(`${API_URL}/api/v1/water/purification`, { headers: { Authorization: `Bearer ${bearerToken}` } }),
      fetch(`${API_URL}/api/v1/water/irrigation`, { headers: { Authorization: `Bearer ${bearerToken}` } }),
      fetch(`${API_URL}/api/v1/water/recycling`, { headers: { Authorization: `Bearer ${bearerToken}` } }),
      fetch(`${API_URL}/api/v1/waste/containers`, { headers: { Authorization: `Bearer ${bearerToken}` } }),
      fetch(`${API_URL}/api/v1/waste/composting`, { headers: { Authorization: `Bearer ${bearerToken}` } }),
      fetch(`${API_URL}/api/v1/waste/recycling`, { headers: { Authorization: `Bearer ${bearerToken}` } }),
      fetch(`${API_URL}/api/v1/waste/hazardous`, { headers: { Authorization: `Bearer ${bearerToken}` } }),
    ]);

    try {
      let snapshot = await fetchSnapshot(activeToken);
      if (snapshot.some((response) => response.status === 401)) {
        const refreshToken = getRefreshToken();
        if (!refreshToken) throw new Error('Session expired. Sign in again to refresh estate data.');
        const refreshed = await refreshAuthToken(refreshToken);
        activeToken = refreshed.access_token;
        setAuthToken(refreshed.access_token);
        setRefreshToken(refreshed.refresh_token);
        setSceneToken(refreshed.access_token);
        snapshot = await fetchSnapshot(activeToken);
      }
      if (snapshot.some((response) => !response.ok)) throw new Error('Unable to load the tenant digital twin, water, or waste scene records.');
      const [
        twinDevices, nextZones, collectionData, purificationData, irrigationData, waterRecyclingData,
        wasteContainers, compostingProcesses, recyclingProcesses, hazardousStorage,
      ] = await Promise.all(snapshot.map((response) => response.json()));
      const devices = Array.isArray(twinDevices) ? twinDevices : [];
      const nextRobots = devices.filter((device) => device.kind === 'robot').map(mapTwinDevice);
      const nextSensors = devices.filter((device) => device.kind === 'sensor').map(mapTwinDevice);
      const nextActuators = devices.filter((device) => device.kind === 'actuator').map(mapTwinDevice);
      const normalized = buildUnifiedEstate(nextRobots, nextSensors, Array.isArray(nextZones) ? nextZones : [], nextActuators);
      const resourceRecords = [
        ...(Array.isArray(collectionData) ? collectionData : []).map((record) => ({
          domain: 'water',
          category: 'Water collection',
          shape: 'water_tank',
          page: '/water-dashboard',
          id: record.id,
          name: record.system_name,
          location: record.location,
          fields: {
            Type: record.collection_type,
            Volume: `${record.current_volume_liters} / ${record.capacity_liters} L`,
            Status: record.active ? 'Configured active' : 'Inactive',
          },
        })),
        ...(Array.isArray(purificationData) ? purificationData : []).map((record) => ({
          domain: 'water',
          category: 'Purification unit',
          shape: 'purification_unit',
          page: '/water-dashboard',
          id: record.id,
          name: record.unit_name,
          fields: { Type: record.purification_type, Status: record.status, 'Flow rate': `${record.flow_rate_lpm ?? '—'} L/min`, Efficiency: `${record.efficiency_percent}%` },
        })),
        ...(Array.isArray(irrigationData) ? irrigationData : []).map((record) => ({
          domain: 'water',
          category: 'Irrigation system',
          shape: 'irrigation_system',
          page: '/water-dashboard',
          id: record.id,
          name: record.system_name,
          fields: { Type: record.irrigation_type, Status: record.status, 'Water per cycle': `${record.water_per_cycle_liters ?? '—'} L`, 'Zone ID': record.zone_id ?? 'Unassigned' },
        })),
        ...(Array.isArray(waterRecyclingData) ? waterRecyclingData : []).map((record) => ({
          domain: 'water',
          category: 'Water recycling loop',
          shape: 'water_loop',
          page: '/water-dashboard',
          id: record.id,
          name: record.loop_name,
          fields: { Type: record.loop_type, Status: record.active ? 'Configured active' : 'Inactive', 'Daily recycled': `${record.daily_recycled_liters} L`, Efficiency: `${record.efficiency_percent}%` },
        })),
        ...(Array.isArray(wasteContainers) ? wasteContainers : []).map((record) => ({
          domain: 'waste',
          category: 'Waste container',
          shape: record.waste_type === 'hazardous' ? 'hazardous_storage' : 'waste_container',
          page: '/waste-dashboard',
          id: record.id,
          name: record.container_name,
          location: record.location,
          fields: { Type: record.waste_type, Load: `${record.current_load_kg} / ${record.capacity_kg} kg`, Status: record.active ? 'Configured active' : 'Inactive' },
        })),
        ...(Array.isArray(compostingProcesses) ? compostingProcesses : []).map((record) => ({
          domain: 'waste',
          category: 'Composting batch',
          shape: 'composting_batch',
          page: '/waste-dashboard',
          id: record.id,
          name: record.process_name,
          fields: { Status: record.status, Stage: record.stage || 'Not set', Weight: `${record.current_weight_kg} kg`, Temperature: `${record.temperature_celsius ?? '—'} °C` },
        })),
        ...(Array.isArray(recyclingProcesses) ? recyclingProcesses : []).map((record) => ({
          domain: 'waste',
          category: 'Recycling batch',
          shape: 'recycling_batch',
          page: '/waste-dashboard',
          id: record.id,
          name: record.process_name,
          fields: { Material: record.material_type, Status: record.status, Input: `${record.input_weight_kg} kg`, Recovery: `${record.recovery_rate_percent}%` },
        })),
        ...(Array.isArray(hazardousStorage) ? hazardousStorage : []).map((record) => ({
          domain: 'waste',
          category: 'Hazardous storage',
          shape: 'hazardous_storage',
          page: '/waste-dashboard',
          id: record.id,
          name: record.chemical_name,
          location: record.storage_location,
          fields: { Type: record.chemical_type, Quantity: `${record.quantity_liters} L`, Condition: record.container_condition, Sealed: record.is_sealed ? 'Yes' : 'No' },
        })),
      ].map((resource) => normalizeEntity({
        id: `domain-${resource.domain}-${resource.category.toLowerCase().replaceAll(' ', '-')}-${resource.id}`,
        type: 'sensor',
        device_id: `${resource.domain}-${resource.id}`,
        name: resource.name,
        device_type: resource.category,
        status: 'unknown',
        adapter_type: 'unknown',
        state: {},
        location: resource.location || 'Unplaced · inferred scene position',
        spatial_status: 'inferred',
        position_configured: false,
        domain_resource: resource,
      }, 'sensor'));

      try {
        const safetyResponse = await fetch(`${API_URL}/api/v1/digital-twin/safety-status`, {
          headers: { Authorization: `Bearer ${activeToken}` },
        });
        const safetyResult = await safetyResponse.json().catch(() => ({}));
        if (!safetyResponse.ok) throw new Error(safetyResult.detail || 'Unable to verify safety status.');
        if (typeof safetyResult.blocked !== 'boolean') throw new Error('Safety status response is invalid.');
        setSafetyStatus(safetyResult);
      } catch (safetyError) {
        console.error('Failed to fetch scene safety status', safetyError);
        setSafetyStatus({
          blocked: true,
          unavailable: true,
          reason: 'Safety status unavailable; device commands are disabled.',
        });
      }

      setRobots(normalized.robots);
      setSensors(normalized.sensors);
      setActuators(normalized.actuators);
      setZones(normalized.zones);
      setDomainResources(resourceRecords);
      const observationTime = new Date();
      setLastSceneUpdateAt(observationTime);
      setAssetHistory((previous) => {
        const next = { ...previous };
        [...normalized.robots, ...normalized.sensors, ...normalized.actuators].forEach((asset) => {
          const key = `${asset.type}:${asset.id}`;
          const value = asset.value ?? asset.state?.value ?? asset.state?.output ?? asset.state?.activity ?? asset.status;
          next[key] = [{ time: observationTime, value, unit: asset.state?.unit || '', position: getExplicitPosition(asset), source: asset.adapter_type || 'scene snapshot' }, ...(previous[key] || [])].slice(0, 120);
        });
        return next;
      });
      const inferredPositionCount = (Array.isArray(nextZones) ? nextZones : []).filter((zone) => !hasSpatialPosition(zone)).length;
      if (sceneViewRef.current !== 'layout') {
        setMessage(normalized.zones.length === 0
          ? 'No live zones are available for this tenant yet.'
          : inferredPositionCount
            ? `${inferredPositionCount} zone positions are inferred for planning; surveyed coordinates are not available from the zone service.`
            : '');
      }
    } catch (error) {
      console.error('Failed to fetch estate scene data', error);
      if (sceneViewRef.current !== 'layout') {
        setMessage(`Live refresh failed; showing the last successful scene. ${error.message || 'Unable to reach the live estate API.'}`);
      }
    }
  }, [sceneToken, token]);

  useEffect(() => {
    refreshSceneData();
    const interval = window.setInterval(refreshSceneData, liveConnected ? 30000 : 5000);
    return () => window.clearInterval(interval);
  }, [liveConnected, refreshSceneData]);

  useEffect(() => {
    if (!sceneToken) return undefined;
    const socket = initializeSocket(sceneToken);
    const handleConnect = () => setLiveConnected(true);
    const handleDisconnect = () => setLiveConnected(false);
    const handleDeviceUpdate = (snapshot) => {
      if (!snapshot?.device_id && snapshot?.id === undefined) return;
      const device = mapTwinDevice(snapshot);
      const updateCollection = (setter) => setter((previous) => mergeTwinDeviceSnapshot(previous, snapshot));
      if (device.type === 'robot') updateCollection(setRobots);
      else if (device.type === 'sensor') updateCollection(setSensors);
      else if (device.type === 'actuator') updateCollection(setActuators);
      const receivedAt = new Date(snapshot.last_updated || Date.now());
      const historyKey = `${device.type}:${device.id}`;
      const value = device.state?.value ?? device.state?.output ?? device.state?.activity ?? device.status;
      setAssetHistory((previous) => {
        const samples = previous[historyKey] || [];
        if (samples[0] && receivedAt.getTime() - samples[0].time.getTime() < 5000) return previous;
        return {
          ...previous,
          [historyKey]: [{ time: receivedAt, value, unit: device.state?.unit || '', position: getExplicitPosition(device), source: device.adapter_type || 'scene snapshot' }, ...samples].slice(0, 120),
        };
      });
      setLastSceneUpdateAt(receivedAt);
    };
    socket.on('connect', handleConnect);
    socket.on('disconnect', handleDisconnect);
    socket.on('digital_twin:device_update', handleDeviceUpdate);
    if (socket.connected) setLiveConnected(true);
    return () => {
      socket.off('connect', handleConnect);
      socket.off('disconnect', handleDisconnect);
      socket.off('digital_twin:device_update', handleDeviceUpdate);
    };
  }, [sceneToken]);

  async function submitCreate(event) {
    event.preventDefault();
    if (!sceneToken) return;
    setSaving(true);
    setMessage('');
    try {
      const isZone = createKind === 'zone';
      const geometryValues = [zoneForm.x, zoneForm.y, zoneForm.z, zoneForm.width, zoneForm.height, zoneForm.depth];
      const hasGeometry = geometryValues.some((value) => value !== '');
      if (isZone && hasGeometry && geometryValues.some((value) => value === '' || !Number.isFinite(Number(value)))) {
        throw new Error('Enter all three position coordinates and all three dimensions as numbers.');
      }
      const zonePayload = {
        name: zoneForm.name,
        description: zoneForm.description,
        location: zoneForm.location,
        spatial_status: zoneForm.spatial_status,
        coordinate_system: zoneForm.coordinate_system || null,
        ...(hasGeometry ? {
          spatial_position: { x: Number(zoneForm.x), y: Number(zoneForm.y), z: Number(zoneForm.z) },
          dimensions: { width: Number(zoneForm.width), height: Number(zoneForm.height), depth: Number(zoneForm.depth) },
        } : {}),
      };
      const response = await fetch(`${API_URL}/api/v1/${isZone ? 'zones' : 'digital-twin/devices'}`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${sceneToken}`, 'Content-Type': 'application/json' },
        body: JSON.stringify(isZone ? zonePayload : {
          ...deviceForm,
          kind: createKind,
          zone_id: deviceForm.zone_id ? Number(deviceForm.zone_id) : null,
          ...(placementPosition ? { position: placementPosition } : {}),
          control_mode: deviceForm.adapter_type === 'serial' ? 'manual' : 'automation',
        }),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.detail || `Unable to create ${isZone ? 'zone' : 'asset'}.`);
      setDeviceForm({ device_id: '', name: '', device_type: '', zone_id: '', adapter_type: 'simulation', scene_model: 'procedural' });
      setZoneForm({ name: '', description: '', location: '', x: '', y: '', z: '', width: '', height: '', depth: '', spatial_status: 'inferred', coordinate_system: '' });
      setShowCreateForm(false);
      setSceneDraft((previous) => ({ ...previous, placementPosition: null }));
      setSceneUndo((previous) => previous.map((snapshot) => ({ ...snapshot, placementPosition: null })));
      setSceneRedo((previous) => previous.map((snapshot) => ({ ...snapshot, placementPosition: null })));
      setPlacementMode(false);
      await refreshSceneData();
      setMessage(`${isZone ? 'Zone' : 'Asset'} created.`);
    } catch (error) {
      setMessage(error.message || 'Unable to create record.');
    } finally {
      setSaving(false);
    }
  }

  function getSceneTemplateConfig() {
    if (createKind !== 'zone') {
      return {
        kind: createKind,
        device_type: deviceForm.device_type,
        adapter_type: deviceForm.adapter_type,
        scene_model: deviceForm.scene_model,
      };
    }
    const config = {
      description: zoneForm.description,
      location: zoneForm.location,
      spatial_status: zoneForm.spatial_status,
      coordinate_system: zoneForm.coordinate_system,
    };
    ['width', 'height', 'depth'].forEach((field) => {
      const dimension = Number(zoneForm[field]);
      if (Number.isFinite(dimension) && dimension > 0) config[field] = dimension;
    });
    return config;
  }

  function applySceneTemplate(template) {
    const config = template.config || {};
    setActiveSceneTemplateId(template.id);
    setSceneTemplateName(template.name);
    setSceneTemplateCategory(template.category);
    if (template.template_type === 'zone') {
      setCreateKind('zone');
      setZoneForm((previous) => ({
        ...previous,
        description: config.description || '',
        location: config.location || '',
        width: config.width == null ? '' : String(config.width),
        height: config.height == null ? '' : String(config.height),
        depth: config.depth == null ? '' : String(config.depth),
        spatial_status: config.spatial_status || 'inferred',
        coordinate_system: config.coordinate_system || '',
      }));
      return;
    }
    setCreateKind(config.kind || 'sensor');
    setDeviceForm((previous) => ({
      ...previous,
      device_type: config.device_type || '',
      adapter_type: config.adapter_type || 'simulation',
      scene_model: config.scene_model || 'procedural',
    }));
  }

  function applySelectedSceneTemplate(value) {
    if (!value) {
      setActiveSceneTemplateId('');
      setSceneTemplateName('');
      setSceneTemplateCategory('');
      return;
    }
    const [source, id] = value.split(':', 2);
    const template = source === 'builtin'
      ? BUILTIN_SCENE_TEMPLATES.find((item) => item.id === id)
      : sceneTemplates.find((item) => String(item.id) === id);
    if (template) applySceneTemplate(template);
  }

  async function saveSceneTemplate() {
    if (!canManageDevices && !canManageZones) return;
    const templateType = createKind === 'zone' ? 'zone' : 'device';
    const existing = sceneTemplates.find((template) => (
      templateType === template.template_type && String(template.id) === String(activeSceneTemplateId)
    ));
    if ((templateType === 'device' && !canManageDevices) || (templateType === 'zone' && !canManageZones)) {
      setMessage(`Permission to manage ${templateType} templates is required.`);
      return;
    }
    if (!sceneTemplateName.trim() || !sceneTemplateCategory.trim()) {
      setMessage('Enter a template name and category before saving.');
      return;
    }
    setSaving(true);
    try {
      const payload = {
        template_type: templateType,
        name: sceneTemplateName.trim(),
        category: sceneTemplateCategory.trim(),
        config: getSceneTemplateConfig(),
      };
      const saved = await fetchEstateApi(
        existing ? `/api/v1/scene/templates/${existing.id}` : '/api/v1/scene/templates',
        {
          method: existing ? 'PUT' : 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        },
      );
      setSceneTemplates((previous) => [
        ...previous.filter((template) => template.id !== saved.id),
        saved,
      ]);
      setActiveSceneTemplateId(String(saved.id));
      setSceneTemplateName(saved.name);
      setSceneTemplateCategory(saved.category);
      setMessage(existing ? 'Scene template updated.' : 'Scene template saved for this tenant.');
    } catch (error) {
      setMessage(error.message || 'Unable to save scene template.');
    } finally {
      setSaving(false);
    }
  }

  async function deleteSceneTemplate() {
    const template = sceneTemplates.find((item) => String(item.id) === String(activeSceneTemplateId));
    if (!template) return;
    if (!window.confirm(`Delete the "${template.name}" template? Existing devices and zones will not be changed.`)) return;
    setSaving(true);
    try {
      await fetchEstateApi(`/api/v1/scene/templates/${template.id}`, { method: 'DELETE' });
      setSceneTemplates((previous) => previous.filter((item) => item.id !== template.id));
      setActiveSceneTemplateId('');
      setSceneTemplateName('');
      setSceneTemplateCategory('');
      setMessage('Scene template deleted. Existing devices and zones were not changed.');
    } catch (error) {
      setMessage(error.message || 'Unable to delete scene template.');
    } finally {
      setSaving(false);
    }
  }

  function beginEditSelected() {
    if (!liveSelectedEntity) return;
    const persistedPosition = liveSelectedEntity.persisted_position || liveSelectedEntity.position;
    const spatialPosition = liveSelectedEntity.type === 'zone'
      ? liveSelectedEntity.spatial_position
      : (liveSelectedEntity.position_configured || liveSelectedEntity.spatial_status === 'surveyed') ? {
        x: persistedPosition?.[0], y: persistedPosition?.[1], z: persistedPosition?.[2],
      } : null;
    const orientation = normalizeOrientation(liveSelectedEntity.orientation);
    const nextEditForm = {
      name: liveSelectedEntity.name || '',
      description: liveSelectedEntity.description || '',
      location: liveSelectedEntity.location || '',
      kind: liveSelectedEntity.type || '',
      device_type: liveSelectedEntity.device_type || liveSelectedEntity.sensor_type || '',
      zone_id: liveSelectedEntity.zone_id ?? '',
      scene_model: liveSelectedEntity.scene_model || 'procedural',
      x: spatialPosition?.x ?? '',
      y: spatialPosition?.y ?? '',
      z: spatialPosition?.z ?? '',
      rotation_x: orientation.x,
      rotation_y: orientation.y,
      rotation_z: orientation.z,
      width: liveSelectedEntity.dimensions?.width ?? '',
      height: liveSelectedEntity.dimensions?.height ?? '',
      depth: liveSelectedEntity.dimensions?.depth ?? '',
      spatial_status: liveSelectedEntity.spatial_status || 'inferred',
      coordinate_system: liveSelectedEntity.coordinate_system || '',
      length_unit: liveSelectedEntity.length_unit || 'm',
    };
    setEditForm(nextEditForm);
    setEditFormBaseline(nextEditForm);
    setPropertyConflict(false);
    setEditingSelected(true);
  }

  async function saveSelected() {
    if (!sceneToken || !liveSelectedEntity) return;
    const isZone = liveSelectedEntity.type === 'zone';
    const hasPosition = [editForm.x, editForm.y, editForm.z].some((value) => value !== '');
    const hasDimensions = [editForm.width, editForm.height, editForm.depth].some((value) => value !== '');
    const hasOrientation = [editForm.rotation_x, editForm.rotation_y, editForm.rotation_z].some((value) => value !== '');
    const positionValues = [editForm.x, editForm.y, editForm.z];
    const dimensionValues = [editForm.width, editForm.height, editForm.depth];
    if ((hasPosition && positionValues.some((value) => value === '' || !Number.isFinite(Number(value))))
      || (hasDimensions && dimensionValues.some((value) => value === '' || !Number.isFinite(Number(value)) || Number(value) <= 0))
      || (hasOrientation && [editForm.rotation_x, editForm.rotation_y, editForm.rotation_z].some((value) => value === '' || !Number.isFinite(Number(value))))) {
      setMessage(hasDimensions ? 'Enter all three dimensions as positive numbers.' : 'Enter all three position coordinates as numbers.');
      return;
    }
    setSaving(true);
    setMessage('');
    try {
      const response = await fetch(`${API_URL}/api/v1/${isZone ? 'zones' : 'digital-twin/devices'}/${liveSelectedEntity.id}`, {
        method: 'PUT',
        headers: { Authorization: `Bearer ${sceneToken}`, 'Content-Type': 'application/json' },
        body: JSON.stringify(isZone ? {
          expected_updated_at: liveSelectedEntity.updated_at,
          name: editForm.name,
          description: editForm.description,
          location: editForm.location,
          spatial_status: editForm.spatial_status,
          coordinate_system: editForm.coordinate_system || null,
          length_unit: editForm.length_unit || 'm',
          ...(hasOrientation ? { orientation: { x: Number(editForm.rotation_x), y: Number(editForm.rotation_y), z: Number(editForm.rotation_z) } } : {}),
          ...(hasPosition ? {
            spatial_position: { x: Number(editForm.x), y: Number(editForm.y), z: Number(editForm.z) },
          } : {}),
          ...(hasDimensions ? {
            dimensions: { width: Number(editForm.width), height: Number(editForm.height), depth: Number(editForm.depth) },
          } : {}),
        } : {
          expected_last_updated: liveSelectedEntity.last_updated,
          name: editForm.name,
          kind: editForm.kind,
          device_type: editForm.device_type,
          scene_model: editForm.scene_model,
          zone_id: editForm.zone_id === '' ? null : Number(editForm.zone_id),
          ...(String(editForm.zone_id ?? '') !== String(liveSelectedEntity.zone_id ?? '') && !hasPosition
            ? { position_configured: false }
            : {}),
          spatial_status: editForm.spatial_status,
          coordinate_system: editForm.coordinate_system || null,
          length_unit: editForm.length_unit || 'm',
          ...(hasPosition ? { position: { x: Number(editForm.x), y: Number(editForm.y), z: Number(editForm.z) } } : {}),
          ...(hasOrientation ? { orientation: { x: Number(editForm.rotation_x), y: Number(editForm.rotation_y), z: Number(editForm.rotation_z) } } : {}),
        }),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) {
        if (response.status === 409) setPropertyConflict(true);
        throw new Error(result.detail || 'Unable to update selected record.');
      }
      setSelectedEntity(isZone ? normalizeEntity(result, 'zone') : mapTwinDevice(result));
      setEditingSelected(false);
      setEditFormBaseline(null);
      setPropertyConflict(false);
      await refreshSceneData();
      setMessage('Selected record updated.');
    } catch (error) {
      setMessage(error.message || 'Unable to update selected record.');
    } finally {
      setSaving(false);
    }
  }

  function renderSelectedPropertyEditor() {
    if (!liveSelectedEntity) return null;
    return (
      <form
        onSubmit={(event) => {
          event.preventDefault();
          saveSelected();
        }}
        className="grid gap-3"
      >
        <fieldset disabled={saving || propertyConflict} className="grid gap-3 disabled:opacity-60">
          <label className="block text-xs text-slate-400">Name
            <input value={editForm.name} onChange={(event) => setEditForm({ ...editForm, name: event.target.value })} className="mt-1 block min-h-10 w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white" />
          </label>
          {liveSelectedEntity.type === 'zone' && <label className="block text-xs text-slate-400">Location
            <input value={editForm.location} onChange={(event) => setEditForm({ ...editForm, location: event.target.value })} className="mt-1 block min-h-10 w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white" />
          </label>}
          {liveSelectedEntity.type === 'zone' && <label className="block text-xs text-slate-400">Description
            <textarea value={editForm.description} onChange={(event) => setEditForm({ ...editForm, description: event.target.value })} rows={3} className="mt-1 block min-h-20 w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white" />
          </label>}
          {liveSelectedEntity.type !== 'zone' && <>
            <label className="block text-xs text-slate-400">Asset kind
              <select value={editForm.kind} onChange={(event) => setEditForm({ ...editForm, kind: event.target.value, scene_model: 'procedural' })} className="mt-1 block min-h-10 w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white">
                <option value="sensor">Sensor</option><option value="robot">Robot</option><option value="actuator">Actuator</option>
              </select>
            </label>
            <label className="block text-xs text-slate-400">Device type
              <input value={editForm.device_type} onChange={(event) => setEditForm({ ...editForm, device_type: event.target.value })} className="mt-1 block min-h-10 w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white" />
            </label>
            <label className="block text-xs text-slate-400">Scene model
              <select aria-label="Selected asset scene model" value={editForm.scene_model} onChange={(event) => setEditForm({ ...editForm, scene_model: event.target.value })} className="mt-1 block min-h-10 w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white">
                {(SCENE_MODEL_OPTIONS[editForm.kind] || SCENE_MODEL_OPTIONS.sensor).map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
              </select>
              <span className="mt-1 block text-[10px] text-slate-500">Illustrative model only; spatial orientation is controlled by the rotation fields below.</span>
            </label>
            <label className="block text-xs text-slate-400">Zone / location
              <select value={editForm.zone_id} onChange={(event) => setEditForm({ ...editForm, zone_id: event.target.value })} className="mt-1 block min-h-10 w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white">
                <option value="">Unassigned</option>{zones.map((zone) => <option key={zone.id} value={zone.id}>{zone.name}</option>)}
              </select>
            </label>
          </>}
          <label className="block text-xs text-slate-400">Spatial status
            <select value={editForm.spatial_status} onChange={(event) => setEditForm({ ...editForm, spatial_status: event.target.value })} className="mt-1 block min-h-10 w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white">
              <option value="inferred">Inferred</option><option value="surveyed">Surveyed</option>
            </select>
          </label>
          <label className="block text-xs text-slate-400">Coordinate system
            <input value={editForm.coordinate_system} onChange={(event) => setEditForm({ ...editForm, coordinate_system: event.target.value })} placeholder="e.g. estate-local-y-up" className="mt-1 block min-h-10 w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white" />
          </label>
          <label className="block text-xs text-slate-400">Length unit
            <input value={editForm.length_unit} onChange={(event) => setEditForm({ ...editForm, length_unit: event.target.value })} className="mt-1 block min-h-10 w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white" />
          </label>
          <div className="grid grid-cols-3 gap-2">
            {['x', 'y', 'z'].map((field) => <label key={field} className="text-xs text-slate-400">Position {field}
              <input type="number" step="any" value={editForm[field]} onChange={(event) => setEditForm({ ...editForm, [field]: event.target.value })} className="mt-1 block min-h-10 w-full rounded border border-slate-700 bg-slate-950 px-2 py-2 text-sm text-white" />
            </label>)}
            {['rotation_x', 'rotation_y', 'rotation_z'].map((field) => <label key={field} className="text-xs text-slate-400">{field.replace('rotation_', 'Rotation ')} (°)
              <input type="number" step="any" value={editForm[field]} onChange={(event) => setEditForm({ ...editForm, [field]: event.target.value })} className="mt-1 block min-h-10 w-full rounded border border-slate-700 bg-slate-950 px-2 py-2 text-sm text-white" />
            </label>)}
          </div>
          <p className="text-[10px] text-slate-500">Position uses the selected coordinate frame and unit; rotation values are degrees.</p>
          {liveSelectedEntity.type === 'zone' && ['width', 'height', 'depth'].map((field) => <label key={field} className="text-xs text-slate-400">{field} ({editForm.length_unit})
            <input type="number" step="any" value={editForm[field]} onChange={(event) => setEditForm({ ...editForm, [field]: event.target.value })} className="mt-1 block min-h-10 w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white" />
          </label>)}
        </fieldset>
        <p role="status" className="text-[10px] text-slate-400">
          {selectedPropertyDirty ? 'Unsaved property changes.' : 'No unsaved property changes.'}
        </p>
        {propertyConflict && <p role="alert" className="rounded border border-amber-800 bg-amber-950/40 p-2 text-xs text-amber-200">
          This record changed on the server. Your draft is preserved; cancel and reload the scene before trying again.
        </p>}
        <div className="flex flex-wrap gap-2">
          <button type="submit" disabled={saving || !selectedPropertyDirty || propertyConflict} className="min-h-10 rounded bg-cyan-800 px-3 py-2 text-xs text-white disabled:opacity-50">{saving ? 'Saving…' : 'Save'}</button>
          <button type="button" onClick={cancelSelectedProperties} disabled={saving} className="min-h-10 rounded border border-slate-700 px-3 py-2 text-xs text-slate-200">Cancel</button>
        </div>
      </form>
    );
  }

  function renderSceneCreateForm() {
    const templateType = createKind === 'zone' ? 'zone' : 'device';
    const availableTemplates = [
      ...BUILTIN_SCENE_TEMPLATES.filter((template) => template.template_type === templateType)
        .map((template) => ({ ...template, optionValue: `builtin:${template.id}` })),
      ...sceneTemplates.filter((template) => template.template_type === templateType)
        .map((template) => ({ ...template, optionValue: `saved:${template.id}` })),
    ];
    const activeTemplateValue = BUILTIN_SCENE_TEMPLATES.some(
      (template) => template.id === activeSceneTemplateId,
    )
      ? `builtin:${activeSceneTemplateId}`
      : activeSceneTemplateId ? `saved:${activeSceneTemplateId}` : '';
    const canManageCurrentTemplate = templateType === 'zone' ? canManageZones : canManageDevices;

    return (
      <form onSubmit={submitCreate} className="grid gap-3 overflow-y-auto pr-1">
        <div>
          <h3 className="text-xs font-semibold text-cyan-100">Create from a reusable template</h3>
          <label className="mt-2 block text-[10px] text-slate-400">Device or zone template
            <select
              aria-label="Apply scene template"
              value={activeTemplateValue}
              onChange={(event) => applySelectedSceneTemplate(event.target.value)}
              className="mt-1 block min-h-10 w-full rounded border border-slate-700 bg-slate-950 px-2 py-2 text-xs text-white"
            >
              <option value="">Start from a blank configuration</option>
              {availableTemplates.map((template) => (
                <option key={template.optionValue} value={template.optionValue}>
                  {template.category} · {template.name}{template.optionValue.startsWith('builtin:') ? ' · built-in' : ''}
                </option>
              ))}
            </select>
          </label>
        </div>
        {createKind !== 'zone' ? <>
          <label className="text-xs text-slate-400">Asset kind
            <select value={createKind} onChange={(event) => {
              const kind = event.target.value;
              setCreateKind(kind);
              setActiveSceneTemplateId('');
              setDeviceForm((previous) => ({
                ...previous,
                adapter_type: kind !== 'actuator' ? 'simulation' : previous.adapter_type,
                scene_model: 'procedural',
              }));
            }} className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white">
              <option value="sensor">Sensor</option><option value="robot">Robot</option><option value="actuator">Actuator</option>
            </select>
          </label>
          <label className="text-xs text-slate-400">Device ID<input required maxLength={100} value={deviceForm.device_id} onChange={(event) => setDeviceForm({ ...deviceForm, device_id: event.target.value })} className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white" /></label>
          <label className="text-xs text-slate-400">Name<input required maxLength={255} value={deviceForm.name} onChange={(event) => setDeviceForm({ ...deviceForm, name: event.target.value })} className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white" /></label>
          <label className="text-xs text-slate-400">Device type<input required maxLength={100} value={deviceForm.device_type} onChange={(event) => setDeviceForm({ ...deviceForm, device_type: event.target.value })} placeholder="camera, temperature, generator, air_conditioner" className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white" /></label>
          <label className="text-xs text-slate-400">Scene model
            <select aria-label="New asset scene model" value={deviceForm.scene_model} onChange={(event) => setDeviceForm({ ...deviceForm, scene_model: event.target.value })} className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white">
              {SCENE_MODEL_OPTIONS[createKind].map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
            </select>
            <span className="mt-1 block text-[10px] text-slate-500">The bundled scene model is illustrative and does not imply a physical connection or live CCTV feed.</span>
          </label>
          <label className="text-xs text-slate-400">Connection
            <select value={deviceForm.adapter_type} onChange={(event) => setDeviceForm({ ...deviceForm, adapter_type: event.target.value })} className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white">
              <option value="simulation">Software simulation</option><option value="serial" disabled={createKind !== 'actuator'}>Arduino Mega onboard LED (USB gateway)</option>
            </select>
          </label>
          <label className="text-xs text-slate-400">Zone
            <select value={deviceForm.zone_id} onChange={(event) => setDeviceForm({ ...deviceForm, zone_id: event.target.value })} className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white">
              <option value="">Unassigned</option>{zones.map((zone) => <option key={zone.id} value={zone.id}>{zone.name}</option>)}
            </select>
          </label>
          {deviceForm.adapter_type === 'serial' && <p className="text-xs text-amber-300">Pilot only: use device ID <code>mega-onboard-led-01</code> and kind Actuator. Commands require the local Arduino gateway to be running.</p>}
        </> : <>
          <label className="text-xs text-slate-400">Zone name<input required maxLength={255} value={zoneForm.name} onChange={(event) => setZoneForm({ ...zoneForm, name: event.target.value })} className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white" /></label>
          <label className="text-xs text-slate-400">Description<input maxLength={500} value={zoneForm.description} onChange={(event) => setZoneForm({ ...zoneForm, description: event.target.value })} className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white" /></label>
          <label className="text-xs text-slate-400">Location<input value={zoneForm.location} onChange={(event) => setZoneForm({ ...zoneForm, location: event.target.value })} className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white" /></label>
          <label className="text-xs text-slate-400">Spatial status<select value={zoneForm.spatial_status} onChange={(event) => setZoneForm({ ...zoneForm, spatial_status: event.target.value })} className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"><option value="inferred">Inferred planning geometry</option><option value="surveyed">Surveyed geometry</option></select></label>
          <label className="text-xs text-slate-400">Coordinate system<input value={zoneForm.coordinate_system} onChange={(event) => setZoneForm({ ...zoneForm, coordinate_system: event.target.value })} placeholder="e.g. local-estate-grid or EPSG:4326" className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white" /></label>
          {['x', 'y', 'z', 'width', 'height', 'depth'].map((field) => <label key={field} className="text-xs text-slate-400">{field === 'x' || field === 'y' || field === 'z' ? `Position ${field.toUpperCase()} (m)` : `${field[0].toUpperCase()}${field.slice(1)} (m)`}
            <input type="number" step="any" value={zoneForm[field]} onChange={(event) => {
              setZoneForm((previous) => ({ ...previous, [field]: event.target.value }));
              if (['x', 'y', 'z'].includes(field) && placementPosition) {
                setSceneDraft((previous) => ({ ...previous, placementPosition: null }));
              }
            }} className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white" />
          </label>)}
          <p className="text-xs text-amber-300">Only set “Surveyed” when geometry and its coordinate reference come from a real site survey.</p>
        </>}
        <details className="rounded border border-slate-800 p-2">
          <summary className="cursor-pointer text-xs font-medium text-cyan-100">Save or manage tenant templates</summary>
          <div className="mt-3 grid gap-2">
            <label className="text-[10px] text-slate-400">Template name
              <input aria-label="Scene template name" value={sceneTemplateName} onChange={(event) => setSceneTemplateName(event.target.value)} maxLength={128} className="mt-1 block min-h-10 w-full rounded border border-slate-700 bg-slate-950 px-2 py-2 text-xs text-white" />
            </label>
            <label className="text-[10px] text-slate-400">Category
              <input aria-label="Scene template category" value={sceneTemplateCategory} onChange={(event) => setSceneTemplateCategory(event.target.value)} maxLength={64} placeholder="Security, climate, power..." className="mt-1 block min-h-10 w-full rounded border border-slate-700 bg-slate-950 px-2 py-2 text-xs text-white" />
            </label>
            <div className="flex flex-wrap gap-2">
              <button type="button" onClick={saveSceneTemplate} disabled={saving || !canManageCurrentTemplate} className="min-h-10 rounded border border-cyan-800 px-3 py-2 text-[10px] text-cyan-100 disabled:opacity-40">
                {sceneTemplates.some((template) => String(template.id) === String(activeSceneTemplateId)) ? 'Update template' : 'Save as template'}
              </button>
              {sceneTemplates.some((template) => String(template.id) === String(activeSceneTemplateId)) && <button type="button" onClick={deleteSceneTemplate} disabled={saving || !canManageCurrentTemplate} className="min-h-10 rounded border border-red-900 px-3 py-2 text-[10px] text-red-200 disabled:opacity-40">Delete template</button>}
            </div>
            <p className="text-[10px] text-slate-500">Templates are tenant-specific and store configuration only. Device IDs, names, live telemetry, and hardware connections are never copied.</p>
          </div>
        </details>
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={() => setPlacementMode((active) => !active)} className={`min-h-10 rounded border px-3 py-2 text-xs ${placementMode ? 'border-amber-500 bg-amber-950 text-amber-100' : 'border-cyan-700 text-cyan-100'}`}>
            {placementMode ? 'Click the viewport to place' : placementPosition ? 'Reposition in viewport' : 'Place in viewport'}
          </button>
          {placementPosition && <span className="text-xs text-cyan-100">Draft position: ({placementPosition.x}, {placementPosition.y}, {placementPosition.z}) m · inferred until surveyed</span>}
        </div>
        <div className="flex flex-wrap gap-2 border-t border-slate-800 pt-3">
          <button type="submit" disabled={saving} className="min-h-10 rounded bg-cyan-800 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">{saving ? 'Saving...' : `Create ${createKind === 'zone' ? 'zone' : 'asset'}`}</button>
          <button type="button" onClick={() => {
            setShowCreateForm(false);
            setSceneDraft((previous) => ({ ...previous, placementPosition: null }));
            setSceneUndo((previous) => previous.map((snapshot) => ({ ...snapshot, placementPosition: null })));
            setSceneRedo((previous) => previous.map((snapshot) => ({ ...snapshot, placementPosition: null })));
            setPlacementMode(false);
          }} className="min-h-10 rounded border border-slate-700 px-4 py-2 text-sm text-slate-200">Cancel</button>
        </div>
      </form>
    );
  }

  async function saveSceneTransforms() {
    if (!sceneToken || saving || !Object.keys(pendingTransforms).length || transformConflict) return;
    setSaving(true);
    setMessage('Saving scene edits...');
    const savedKeys = [];
    const savedNodeResults = {};
    const failedKeys = [];
    let conflict = false;
    let requestError = '';
    try {
      for (const [key, transform] of Object.entries(pendingTransforms)) {
        const [type, id] = key.split(':');
        const isEstateNode = id.startsWith('estate-node-');
        const isZone = type === 'zone' || isEstateNode;
        const nodeId = isEstateNode ? id.slice('estate-node-'.length) : null;
        const payload = isEstateNode ? {
          expected_updated_at: transform.expectedUpdatedAt,
          ...(transform.expectedCanonicalTwinUpdatedAt ? {
            expected_canonical_twin_updated_at: transform.expectedCanonicalTwinUpdatedAt,
          } : {}),
          position: transform.position,
          orientation: transform.orientation,
          spatial_status: transform.spatialStatus || 'inferred',
          coordinate_system: transform.coordinateSystem || 'site-local',
          length_unit: transform.lengthUnit || 'm',
          ...(transform.dimensions ? { dimensions: {
            x: transform.dimensions.width,
            y: transform.dimensions.height,
            z: transform.dimensions.depth,
          } } : {}),
        } : {
          ...(isZone
            ? { spatial_position: transform.position, expected_updated_at: transform.expectedUpdatedAt }
            : { position: transform.position, expected_last_updated: transform.expectedUpdatedAt }),
          orientation: transform.orientation,
          ...(isZone && transform.dimensions ? { dimensions: transform.dimensions } : {}),
        };
        try {
          const endpoint = isEstateNode
            ? `${API_URL}/api/v1/estate-layout/nodes/${nodeId}`
            : `${API_URL}/api/v1/${isZone ? 'zones' : 'digital-twin/devices'}/${id}`;
          let result;
          if (isEstateNode) {
            result = await fetchEstateApi(`/api/v1/estate-layout/nodes/${nodeId}`, {
              method: 'PUT',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify(payload),
            });
          } else {
            const response = await fetch(endpoint, {
              method: 'PUT',
              headers: { Authorization: `Bearer ${sceneToken}`, 'Content-Type': 'application/json' },
              body: JSON.stringify(payload),
            });
            result = await response.json().catch(() => ({}));
            if (!response.ok) {
              failedKeys.push(key);
              if (response.status === 409) conflict = true;
              if (!requestError) requestError = result.detail || 'Unable to save scene transform.';
              continue;
            }
          }
          if (isEstateNode) savedNodeResults[key] = result;
        } catch (error) {
          failedKeys.push(key);
          if (error.status === 409) conflict = true;
          if (!requestError) requestError = error.message || 'Unable to save scene transform.';
          continue;
        }
        savedKeys.push(key);
      }
      if (savedKeys.length) {
        const keepUnchangedDrafts = (snapshot) => ({
          ...snapshot,
          transforms: Object.fromEntries(
            Object.entries(snapshot.transforms).filter(([key]) => !savedKeys.includes(key))
          ),
        });
        setSceneDraft((previous) => ({
          ...previous,
          transforms: Object.fromEntries(
            Object.entries(previous.transforms).filter(([key]) => !savedKeys.includes(key))
          ),
        }));
        setSceneUndo((previous) => previous.map(keepUnchangedDrafts));
        setSceneRedo((previous) => previous.map(keepUnchangedDrafts));
        if (layoutPreview) {
          setEstateNodes((previous) => previous.map((node) => savedNodeResults[`zone:estate-node-${node.id}`] || node));
          const linkedSpatialEditsSaved = savedKeys.some(
            (key) => pendingTransforms[key]?.expectedCanonicalTwinUpdatedAt,
          );
          if (linkedSpatialEditsSaved && selectedEstateId) {
            setEstateBindings([]);
            try {
              const [bindingData] = await Promise.all([
                fetchEstateApi(`/api/v1/estate-layout/${selectedEstateId}/operational-bindings`),
                refreshSceneData(),
              ]);
              setEstateBindings(Array.isArray(bindingData.bindings) ? bindingData.bindings : []);
            } catch (error) {
              setEstateError(`Linked position was saved, but site bindings could not refresh: ${error.message || 'refresh failed'}`);
            }
          }
        } else {
          await refreshSceneData();
        }
      }
      if (conflict) {
        setTransformConflict(true);
        setMessage('A scene object changed on the server. Your draft is preserved; discard it or re-enter the change after refreshing.');
      } else if (failedKeys.length) {
        setMessage(`${savedKeys.length} scene edit(s) saved; ${failedKeys.length} failed. ${requestError} Failed drafts remain unsaved.`);
      } else {
        setTransformConflict(false);
        setMessage(`${savedKeys.length} scene edit(s) saved.`);
      }
    } catch (error) {
      setMessage(error.message || 'Unable to save scene transforms.');
    } finally {
      setSaving(false);
    }
  }

  async function deleteSelected() {
    if (!sceneToken || !liveSelectedEntity) return;
    const isZone = liveSelectedEntity.type === 'zone';
    if (!window.confirm(`Delete ${isZone ? 'zone' : 'asset'} "${liveSelectedEntity.name}"?`)) return;
    setSaving(true);
    setMessage('');
    try {
      const response = await fetch(`${API_URL}/api/v1/${isZone ? 'zones' : 'digital-twin/devices'}/${liveSelectedEntity.id}`, {
        method: 'DELETE',
        headers: { Authorization: `Bearer ${sceneToken}` },
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.detail || 'Unable to delete selected record.');
      setSelectedEntity(null);
      await refreshSceneData();
      setMessage(`${isZone ? 'Zone' : 'Asset'} deleted.`);
    } catch (error) {
      setMessage(error.message || 'Unable to delete selected record.');
    } finally {
      setSaving(false);
    }
  }

  async function sendSelectedCommand(command) {
    if (!sceneToken || !liveSelectedEntity || !['robot', 'actuator'].includes(liveSelectedEntity.type)) return;
    const confirmationRequired = command !== 'stop' && command !== 'off'
      && (liveSelectedEntity.commissioned !== true
        || liveSelectedEntity.adapter_type !== 'simulation'
        || liveSelectedEntity.automation_policy?.require_operator_confirmation === true);
    if (confirmationRequired && !window.confirm(
      `Confirm ${command} for ${liveSelectedEntity.name || 'this device'}? This device is uncommissioned or requires confirmation.`,
    )) return;
    if (liveSelectedEntity.control_mode !== 'manual') {
      setCommandFeedback(`Manual commands require Manual control mode (current: ${liveSelectedEntity.control_mode || 'unknown'}).`);
      return;
    }
    if (safetyStatus?.blocked !== false) {
      setCommandFeedback(safetyStatus?.reason || 'Safety status is not available; device commands are disabled.');
      return;
    }
    setCommandPending(true);
    setCommandFeedback('');
    try {
      const response = await fetch(`${API_URL}/api/v1/digital-twin/devices/${liveSelectedEntity.id}/control`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${sceneToken}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ command, confirmed: confirmationRequired }),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.detail || 'Command was rejected.');
      const updated = mapTwinDevice(result);
      const setter = updated.type === 'robot' ? setRobots : setActuators;
      setter((previous) => mergeTwinDeviceSnapshot(previous, result));
      const delivery = result.state?.last_command_delivery;
      const outcome = delivery?.confirmed ? 'Confirmed' : 'Accepted';
      const confirmation = delivery?.message ? ` ${delivery.message}.` : '';
      const acknowledgedAt = delivery?.acknowledged_at || result.last_updated;
      const timestampLabel = delivery?.acknowledged_at ? 'Acknowledged at' : 'Recorded at';
      const timestamp = acknowledgedAt ? new Date(acknowledgedAt).toLocaleString() : 'time unavailable';
      setCommandFeedback(`${outcome}: ${command}.${confirmation} ${timestampLabel} ${timestamp}.`);
    } catch (error) {
      setCommandFeedback(error.message || 'Command failed.');
    } finally {
      setCommandPending(false);
    }
  }

  async function submitSelectedRecommendationFeedback(item, action) {
    if (!sceneToken) return;
    const existing = recommendationFeedback[item.recommendation_id];
    setRecommendationFeedbackPending(true);
    setRecommendationFeedbackError('');
    try {
      const response = await fetch(
        `${API_URL}/api/v1/digital-twin/recommendations/${item.recommendation_id}/feedback`,
        {
          method: 'POST',
          headers: {
            Authorization: `Bearer ${sceneToken}`,
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({
            action,
            consent_to_evaluation: recommendationFeedbackConsent,
            correction_of_id: existing?.id,
          }),
        },
      );
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.detail || 'Unable to save recommendation response.');
      setRecommendationFeedback((current) => ({
        ...current,
        [item.recommendation_id]: result,
      }));
    } catch (error) {
      setRecommendationFeedbackError(error.message || 'Unable to save recommendation response.');
    } finally {
      setRecommendationFeedbackPending(false);
    }
  }

  async function removeSelectedRecommendationFeedback(recommendationId) {
    const existing = recommendationFeedback[recommendationId];
    if (!sceneToken || !existing) return;
    setRecommendationFeedbackPending(true);
    setRecommendationFeedbackError('');
    try {
      const response = await fetch(
        `${API_URL}/api/v1/digital-twin/recommendations/feedback/${existing.id}`,
        { method: 'DELETE', headers: { Authorization: `Bearer ${sceneToken}` } },
      );
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.detail || 'Unable to remove recommendation response.');
      setRecommendationFeedback((current) => {
        const next = { ...current };
        delete next[recommendationId];
        return next;
      });
    } catch (error) {
      setRecommendationFeedbackError(error.message || 'Unable to remove recommendation response.');
    } finally {
      setRecommendationFeedbackPending(false);
    }
  }

  async function setSelectedDeviceInterlock(active) {
    if (!sceneToken || !liveSelectedEntity || liveSelectedEntity.type === 'zone') return;
    const reason = interlockReasonDraft.trim();
    if (active && !reason) {
      setCommandFeedback('Enter a reason before applying the device interlock.');
      return;
    }
    setInterlockPending(true);
    setCommandFeedback('');
    try {
      const response = await fetch(`${API_URL}/api/v1/digital-twin/devices/${liveSelectedEntity.id}/interlock`, {
        method: 'PUT',
        headers: {
          Authorization: `Bearer ${sceneToken}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ active, reason: active ? reason : null }),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.detail || 'Unable to update device interlock.');
      const updated = mapTwinDevice(result);
      const setter = updated.type === 'robot' ? setRobots : updated.type === 'sensor' ? setSensors : setActuators;
      setter((previous) => mergeTwinDeviceSnapshot(previous, result));
      setInterlockReasonDraft('');
      setCommandFeedback(active ? 'Device interlock applied.' : 'Device interlock cleared.');
    } catch (error) {
      setCommandFeedback(error.message || 'Unable to update device interlock.');
    } finally {
      setInterlockPending(false);
    }
  }

  const selectedEntityKey = selectedEntity ? `${selectedEntity.type}:${selectedEntity.id}` : '';
  const selectedCollection = layoutPreview
    ? estateNodes.map(mapEstateNodeToSceneZone)
    : selectedEntity?.type === 'zone'
      ? zones
      : selectedEntity?.type === 'robot'
        ? robots
        : selectedEntity?.type === 'actuator'
          ? actuators
          : [...sensors, ...domainResources];
  const liveSelectedEntity = selectedCollection.find((entity) => String(entity.id) === String(selectedEntity?.id)) || selectedEntity;
  useEffect(() => {
    if (liveSelectedEntity?.type !== 'sensor') {
      setSimulationReadingDraft({ value: '', unit: '' });
      return;
    }
    setSimulationReadingDraft({
      value: liveSelectedEntity.state?.value ?? liveSelectedEntity.value ?? '',
      unit: liveSelectedEntity.state?.unit ?? liveSelectedEntity.unit ?? '',
    });
  }, [
    liveSelectedEntity?.id,
    liveSelectedEntity?.last_updated,
    liveSelectedEntity?.state?.unit,
    liveSelectedEntity?.state?.value,
    liveSelectedEntity?.type,
    liveSelectedEntity?.unit,
    liveSelectedEntity?.value,
  ]);
  const selectedEstateBinding = liveSelectedEntity?.estate_node_id
    ? estateBindings.find((binding) => String(binding.estate_node_id) === String(liveSelectedEntity.estate_node_id))
    : null;
  const linkedTwinSpatialSyncReady = !liveSelectedEntity?.canonical_twin_id || Boolean(
    canManageDevices
    && selectedEstateBinding?.state === 'bound'
    && selectedEstateBinding.last_updated,
  );
  const historyCutoff = Date.now() - HISTORY_RANGES[historyRange];
  const selectedHistory = (assetHistory[selectedEntityKey] || []).filter((sample) => sample.time.getTime() >= historyCutoff);
  const selectedTrail = selectedHistory.filter((sample) => sample.position);
  const selectedFreshness = liveSelectedEntity?.type !== 'zone'
    ? getDataFreshness(liveSelectedEntity?.last_updated)
    : null;
  const commandUnavailableReason = getCommandUnavailableReason({
    asset: liveSelectedEntity,
    freshness: selectedFreshness,
    safetyStatus,
    canControlDevices,
  });
  const cameraMediaSelected = liveSelectedEntity && /camera|video|imaging/i.test(`${liveSelectedEntity.name || ''} ${liveSelectedEntity.device_type || ''} ${liveSelectedEntity.sensor_type || ''}`);
  const selectedDeviceId = liveSelectedEntity?.domain_resource ? null : selectedEntity?.id;
  const selectedDeviceType = selectedEntity?.type;
  const selectedDeviceIdentifier = liveSelectedEntity?.device_id;

  function focusSelectedEntity() {
    if (!liveSelectedEntity) return;
    const position = normalizePosition(liveSelectedEntity);
    setCameraFocusTarget(position);
    if (liveSelectedEntity.type === 'zone') {
      const dimensions = normalizeSize(liveSelectedEntity.size);
      setCameraFocusRadius(Math.max(Math.hypot(dimensions[0] / 2, dimensions[1] / 2, dimensions[2] / 2), 3));
    } else {
      setCameraFocusRadius(4);
    }
    setCameraRevision((revision) => revision + 1);
  }

  editorShortcutRef.current = {
    canEditSelection: Boolean(sceneEditActive && selectedEntity && !saving && (
      layoutPreview
        ? layoutEditMode && canManageZones && liveSelectedEntity?.estate_node_id
        : editMode && (selectedEntity.type === 'zone' ? canManageZones : canManageDevices)
    )),
    canUndo: sceneUndo.length > 0,
    canRedo: sceneRedo.length > 0,
    editMode: layoutEditMode || editMode,
    layoutEditMode,
    layoutPreview,
    liveSelectedEntity,
    selectedEntity,
    fit: fitScene,
    focus: focusSelectedEntity,
    undo: undoSceneTransform,
    redo: redoSceneTransform,
    saveDelete: () => {
      if (!editorShortcutRef.current.canEditSelection) return;
      if (layoutPreview) deleteSelectedEstateNode();
      else deleteSelected();
    },
    transform: (mode) => {
      if (!editorShortcutRef.current.canEditSelection || (mode === 'scale' && selectedEntity?.type !== 'zone')) return;
      setTransformMode(mode);
      setInteractionMode('select');
    },
    selectAllLayoutNodes: () => {
      setSelectedEstateNodeIds(estateNodes.map((node) => String(node.id)));
      if (estateNodes.length) {
        const firstNode = estateNodes[0];
        setSelectedEntity(normalizeEntity(mapEstateNodeToSceneZone(firstNode, 0), 'zone'));
      }
    },
  };

  useEffect(() => {
    try {
      setKeyboardShortcutsEnabled(window.localStorage.getItem('aegis.scene-keyboard-shortcuts') !== 'off');
    } catch {
      // Browser storage can be disabled. The current session still supports the toggle.
    }
  }, []);

  useEffect(() => {
    if (!keyboardShortcutsEnabled) return undefined;
    const handleEditorShortcut = (event) => {
      const target = event.target;
      if (target instanceof HTMLElement && (
        target.isContentEditable || ['INPUT', 'SELECT', 'TEXTAREA'].includes(target.tagName)
      )) return;
      const actions = editorShortcutRef.current;
      const key = event.key.toLowerCase();
      const numpadPresets = {
        Numpad1: event.ctrlKey || event.metaKey ? 'back' : 'front',
        Numpad3: event.ctrlKey || event.metaKey ? 'left' : 'side',
        Numpad7: event.ctrlKey || event.metaKey ? 'bottom' : 'top',
      };
      const numpadOrbit = {
        Numpad2: { elevation: -1 },
        Numpad4: { azimuth: -1 },
        Numpad6: { azimuth: 1 },
        Numpad8: { elevation: 1 },
      };
      const presets = { '1': 'top', '2': 'front', '3': 'side', '4': 'isometric' };
      if (numpadOrbit[event.code] && !event.ctrlKey && !event.metaKey) {
        event.preventDefault();
        const orbitDirection = numpadOrbit[event.code];
        const step = Math.PI / 12;
        setCameraOrbit((previous) => ({
          azimuth: previous.azimuth + (orbitDirection.azimuth || 0) * step,
          elevation: previous.elevation + (orbitDirection.elevation || 0) * step,
        }));
        setInteractionMode('orbit');
      } else if (numpadPresets[event.code]) {
        event.preventDefault();
        selectCameraPreset(numpadPresets[event.code]);
        setCameraFocusTarget(null);
        setInteractionMode('orbit');
      } else if (event.key === '0' || event.key === 'Home') {
        event.preventDefault();
        actions.fit();
      } else if ((event.ctrlKey || event.metaKey) && key === 'z') {
        event.preventDefault();
        if (actions.canUndo) actions.undo();
      } else if ((event.ctrlKey || event.metaKey) && key === 'y') {
        event.preventDefault();
        if (actions.canRedo) actions.redo();
      } else if (actions.canEditSelection && ['w', 'e', 'r'].includes(key)) {
        actions.transform({ w: 'translate', e: 'rotate', r: 'scale' }[key]);
        if (key !== 'r' || actions.selectedEntity?.type === 'zone') event.preventDefault();
      } else if (key === 'f' && actions.liveSelectedEntity) {
        event.preventDefault();
        actions.focus();
      } else if ((event.key === 'Delete' || event.key === 'Backspace') && actions.canEditSelection) {
        event.preventDefault();
        actions.saveDelete();
      } else if (presets[event.key]) {
        selectCameraPreset(presets[event.key]);
        setCameraFocusTarget(null);
        setInteractionMode('orbit');
      } else if (!event.ctrlKey && !event.metaKey && event.key.length === 1) {
        const operatorPreset = OPERATOR_CAMERA_PRESETS.find(
          (preset) => preset.shortcut.toLowerCase() === key,
        );
        if (operatorPreset) {
          event.preventDefault();
          selectCameraPreset(operatorPreset.id);
          setCameraFocusTarget(null);
          setInteractionMode('orbit');
        }
      } else if (event.key === '+' || event.key === '=') {
        setZoomLevel((previous) => Math.max(0.55, previous / 1.2));
      } else if (event.key === '-') {
        setZoomLevel((previous) => Math.min(2.2, previous * 1.2));
      } else if (event.key === 'Escape' && actions.editMode) {
        setSelectedEstateNodeIds([]);
        setSelectedEntity(null);
        setTransformMode('select');
      } else if (actions.layoutEditMode && (event.ctrlKey || event.metaKey) && key === 'a') {
        event.preventDefault();
        actions.selectAllLayoutNodes();
      }
    };
    window.addEventListener('keydown', handleEditorShortcut);
    return () => window.removeEventListener('keydown', handleEditorShortcut);
  }, [keyboardShortcutsEnabled]);

  useEffect(() => {
    if (!sceneToken || !selectedDeviceId || selectedDeviceType === 'zone') {
      setSelectedRecommendations([]);
      setRecommendationFeedbackError('');
      return undefined;
    }

    let cancelled = false;
    setSelectedRecommendations([]);
    setRecommendationFeedbackError('');
    const loadRecommendations = async () => {
      const [healthResponse, feedbackResponse] = await Promise.all([
        fetch(`${API_URL}/api/v1/digital-twin/health`, {
          headers: { Authorization: `Bearer ${sceneToken}` },
        }),
        canControlDevices ? fetch(`${API_URL}/api/v1/digital-twin/recommendations/feedback`, {
          headers: { Authorization: `Bearer ${sceneToken}` },
        }) : Promise.resolve(null),
      ]);
      const [healthResult, feedbackResult] = await Promise.all([
        healthResponse.json().catch(() => ({})),
        feedbackResponse ? feedbackResponse.json().catch(() => ({})) : {},
      ]);
      if (!healthResponse.ok) {
        throw new Error(healthResult.detail || 'Unable to load asset recommendations.');
      }
      if (cancelled) return;
      const allRecommendations = [
        ...(healthResult.recommendations || []),
        ...(healthResult.optimization || []),
        ...(healthResult.adaptation || []),
      ];
      setSelectedRecommendations(selectDeviceRecommendations(
        allRecommendations,
        selectedDeviceIdentifier,
      ));
      if (feedbackResponse?.ok) {
        setRecommendationFeedback(feedbackResult.feedback || {});
      } else if (feedbackResponse) {
        setRecommendationFeedbackError(
          feedbackResult.detail || 'Unable to load recommendation responses.',
        );
      } else {
        setRecommendationFeedback({});
      }
    };
    loadRecommendations().catch((error) => {
      if (!cancelled) {
        setRecommendationFeedbackError(error.message || 'Unable to load asset recommendations.');
      }
    });
    return () => { cancelled = true; };
  }, [canControlDevices, sceneToken, selectedDeviceId, selectedDeviceIdentifier, selectedDeviceType]);

  useEffect(() => {
    if (!sceneToken || !selectedDeviceId || selectedDeviceType === 'zone') {
      setCameraMedia([]);
      return undefined;
    }
    let cancelled = false;
    const loadHistoryAndMedia = async () => {
      setHistoryLoading(true);
      try {
        const after = new Date(Date.now() - HISTORY_RANGES[historyRange]).toISOString();
        const historyResponse = await fetch(`${API_URL}/api/v1/digital-twin/devices/${selectedDeviceId}/history?limit=120&after=${encodeURIComponent(after)}`, {
          headers: { Authorization: `Bearer ${sceneToken}` },
        });
        const historyResult = await historyResponse.json().catch(() => ({}));
        if (!historyResponse.ok) throw new Error(historyResult.detail || 'Unable to load persisted telemetry history.');
        if (!cancelled) {
          const historyKey = `${selectedDeviceType}:${selectedDeviceId}`;
          const persisted = (Array.isArray(historyResult.data) ? historyResult.data : []).map((entry) => {
            const snapshot = entry.snapshot || {};
            const state = snapshot.state || {};
            return {
              time: new Date(entry.recorded_at),
              value: state.value ?? state.output ?? state.activity ?? snapshot.status,
              unit: state.unit || '',
              position: getExplicitPosition(snapshot),
              source: snapshot.adapter_type || 'digital-twin snapshot',
            };
          }).reverse();
          setAssetHistory((previous) => {
            const cutoff = Date.now() - HISTORY_RANGES[historyRange];
            const combined = [...persisted, ...(previous[historyKey] || []).filter((sample) => sample.time.getTime() >= cutoff)];
            const unique = new Map(combined.map((sample) => [sample.time.getTime(), sample]));
            return {
              ...previous,
              [historyKey]: [...unique.values()]
                .filter((sample) => sample.time.getTime() >= cutoff)
                .sort((a, b) => b.time.getTime() - a.time.getTime())
                .slice(0, 120),
            };
          });
        }
        if (cameraMediaSelected) {
          const mediaResponse = await fetch(`${API_URL}/api/v1/digital-twin/devices/${selectedDeviceId}/media`, {
            headers: { Authorization: `Bearer ${sceneToken}` },
          });
          const mediaResult = await mediaResponse.json().catch(() => ({}));
          if (!mediaResponse.ok) throw new Error(mediaResult.detail || 'Unable to load camera media.');
          if (!cancelled) setCameraMedia(Array.isArray(mediaResult.data) ? mediaResult.data : []);
        } else if (!cancelled) {
          setCameraMedia([]);
        }
      } catch (historyError) {
        if (!cancelled) setMessage(historyError.message || 'Unable to load persisted asset history.');
      } finally {
        if (!cancelled) setHistoryLoading(false);
      }
    };
    loadHistoryAndMedia();
    return () => { cancelled = true; };
  }, [cameraMediaSelected, historyRange, sceneToken, selectedDeviceId, selectedDeviceType]);

  useEffect(() => {
    if (!sceneToken || !selectedDeviceId || selectedDeviceType === 'zone' || !canReadAudit) {
      setDeviceCommandHistory([]);
      setCommandHistoryError('');
      setCommandHistoryLoading(false);
      return undefined;
    }

    let cancelled = false;
    setDeviceCommandHistory([]);
    setCommandHistoryError('');
    setCommandHistoryLoading(true);
    fetch(`${API_URL}/api/v1/digital-twin/devices/${selectedDeviceId}/commands?limit=50`, {
      headers: { Authorization: `Bearer ${sceneToken}` },
    })
      .then(async (response) => {
        const result = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(result.detail || 'Unable to load command audit history.');
        return result;
      })
      .then((result) => {
        if (!cancelled) setDeviceCommandHistory(Array.isArray(result.data) ? result.data : []);
      })
      .catch((error) => {
        if (!cancelled) setCommandHistoryError(error.message || 'Unable to load command audit history.');
      })
      .finally(() => {
        if (!cancelled) setCommandHistoryLoading(false);
      });

    return () => { cancelled = true; };
  }, [canReadAudit, sceneToken, selectedDeviceId, selectedDeviceType]);

  async function uploadCameraMedia(event) {
    event.preventDefault();
    if (!cameraMediaFile || !liveSelectedEntity || !sceneToken) return;
    setMediaUploading(true);
    setMessage('');
    try {
      const body = new FormData();
      body.append('file', cameraMediaFile);
      const response = await fetch(`${API_URL}/api/v1/digital-twin/devices/${liveSelectedEntity.id}/media`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${sceneToken}` },
        body,
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.detail || 'Unable to upload camera media.');
      setCameraMedia((previous) => [result, ...previous]);
      setCameraMediaFile(null);
      event.target.reset();
      setMessage('Camera media uploaded and retained according to the configured policy.');
    } catch (uploadError) {
      setMessage(uploadError.message || 'Unable to upload camera media.');
    } finally {
      setMediaUploading(false);
    }
  }

  async function downloadCameraMedia(media) {
    try {
      const response = await fetch(`${API_URL}${media.content_url}`, {
        headers: { Authorization: `Bearer ${sceneToken}` },
      });
      if (!response.ok) throw new Error('Unable to download camera media.');
      const objectUrl = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = objectUrl;
      link.download = media.name;
      link.click();
      URL.revokeObjectURL(objectUrl);
    } catch (downloadError) {
      setMessage(downloadError.message || 'Unable to download camera media.');
    }
  }
  const allAssets = [...robots, ...sensors, ...actuators, ...domainResources];
  const visibleSceneCatalogAssets = sceneAssetCatalog.filter((asset) => {
    const query = sceneAssetQuery.trim().toLowerCase();
    return !query || [asset.name, asset.category, asset.description, asset.source, asset.license]
      .some((value) => String(value || '').toLowerCase().includes(query));
  });
  const previewAsset = sceneAssetCatalog.find((asset) => asset.id === previewAssetId);
  const viewAssets = layoutPreview ? [] : allAssets;
  const sceneZones = layoutPreview
    ? estateNodes.filter((node) => !node.node_metadata?.hidden).map(mapEstateNodeToSceneZone)
    : zones;
  const sceneStatusCounts = viewAssets.reduce((counts, asset) => {
    const status = getSceneStatus(asset);
    counts[status] += 1;
    return counts;
  }, { normal: 0, warning: 0, critical: 0, offline: 0, unknown: 0 });
  const scenePerformanceState = classifyScenePerformance(performanceSample);
  const sceneSourceCounts = viewAssets.reduce((counts, asset) => {
    counts[getSceneSource(asset)] += 1;
    return counts;
  }, { simulated: 0, configured: 0, unknown: 0 });
  const visibleAssets = layoutPreview ? [] : filterSceneAssets(allAssets, assetSearch, sceneFilters);
  const visibleSceneZones = filterSceneZones(sceneZones, sceneFilters);
  const statusFilterOptions = [...new Set(allAssets.flatMap((asset) => {
    const status = String(asset.status || 'unknown').toLowerCase();
    const readingStatus = String(asset.state?.reading_status || '').toLowerCase();
    return ['warning', 'critical'].includes(readingStatus) ? [status, readingStatus] : [status];
  }))].sort();
  const sceneRobots = visibleAssets.filter((asset) => asset.type === 'robot');
  const sceneSensors = visibleAssets.filter((asset) => asset.type === 'sensor');
  const sceneActuators = visibleAssets.filter((asset) => asset.type === 'actuator');
  const selectedZoneAssets = liveSelectedEntity?.type === 'zone'
    ? allAssets.filter((asset) => String(asset.zone_id ?? '') === String(liveSelectedEntity.id))
    : [];
  const outlinerEntities = layoutPreview
    ? estateNodes.map((node, index) => ({ ...mapEstateNodeToSceneZone(node, index), type: 'zone' }))
    : [
      ...visibleSceneZones.map((zone) => ({ ...zone, type: 'zone' })),
      ...visibleAssets,
    ];
  const selectedPropertyDirty = Boolean(
    editingSelected && editFormBaseline && JSON.stringify(editForm) !== JSON.stringify(editFormBaseline),
  );
  const filteredOutlinerEntities = outlinerEntities.filter((entity) => {
    const query = outlinerQuery.trim().toLowerCase();
    return !query || [entity.name, entity.type, entity.node_type, entity.device_id, entity.location]
      .some((value) => String(value || '').toLowerCase().includes(query));
  });
  const hasRouteData = sceneRobots.some(hasReportedRoute);
  const hasCoverageData = sceneSensors.some(hasConfiguredCoverage);
  const hasTrailData = selectedTrail.length >= 2;
  const resetSceneFilters = () => {
    setAssetSearch('');
    setSceneFilters({
      zoneId: 'all',
      type: 'all',
      status: 'all',
      connectivity: 'all',
      adapter: 'all',
      controlMode: 'all',
      spatial: 'all',
      alerts: 'all',
    });
  };

  async function updateSelectedDevice(patch, successMessage) {
    if (!sceneToken || !liveSelectedEntity || liveSelectedEntity.type === 'zone') return;
    setSaving(true);
    setMessage('');
    try {
      const response = await fetch(`${API_URL}/api/v1/digital-twin/devices/${liveSelectedEntity.id}`, {
        method: 'PUT',
        headers: { Authorization: `Bearer ${sceneToken}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ...patch,
          expected_last_updated: liveSelectedEntity.last_updated,
        }),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.detail || 'Unable to update device settings.');
      const updated = mapTwinDevice(result);
      const setter = updated.type === 'robot' ? setRobots : updated.type === 'sensor' ? setSensors : setActuators;
      setter((previous) => mergeTwinDeviceSnapshot(previous, result));
      setMessage(successMessage);
    } catch (error) {
      setMessage(error.message || 'Unable to update device settings.');
    } finally {
      setSaving(false);
    }
  }

  function mergeDeviceSnapshot(snapshot) {
    const updated = mapTwinDevice(snapshot);
    const setter = updated.type === 'robot' ? setRobots : updated.type === 'sensor' ? setSensors : setActuators;
    setter((previous) => mergeTwinDeviceSnapshot(previous, snapshot));
  }

  async function saveSimulationReading(event) {
    event.preventDefault();
    if (
      !sceneToken
      || liveSelectedEntity?.type !== 'sensor'
      || liveSelectedEntity.adapter_type !== 'simulation'
    ) return;
    const value = Number(simulationReadingDraft.value);
    const unit = simulationReadingDraft.unit.trim();
    if (!Number.isFinite(value) || !unit) {
      setMessage('Enter a finite numeric reading and a unit before saving.');
      return;
    }

    setSaving(true);
    setMessage('');
    try {
      const response = await fetch(`${API_URL}/api/v1/digital-twin/devices/${liveSelectedEntity.id}/simulation-reading`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${sceneToken}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({
          expected_last_updated: liveSelectedEntity.last_updated,
          value,
          unit,
        }),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.detail || 'Unable to save simulated reading.');
      if (result.device) mergeDeviceSnapshot(result.device);
      setMessage('Saved simulated reading to the device state and persisted telemetry history.');
    } catch (error) {
      setMessage(error.message || 'Unable to save simulated reading.');
    } finally {
      setSaving(false);
    }
  }

  async function advanceSimulation() {
    if (!sceneToken || !canControlDevices) return;
    setSimulationPending(true);
    setMessage('');
    try {
      const response = await fetch(`${API_URL}/api/v1/digital-twin/tick`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${sceneToken}` },
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.detail || 'Unable to advance simulation.');
      (Array.isArray(result.devices) ? result.devices : []).forEach(mergeDeviceSnapshot);
      setMessage(`Simulation advanced for ${Number(result.updated) || 0} device(s).`);
    } catch (error) {
      setMessage(error.message || 'Unable to advance simulation.');
    } finally {
      setSimulationPending(false);
    }
  }

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 p-4 md:p-6">
      <a
        href="#scene-editor-main"
        className="fixed left-4 top-4 z-100 -translate-y-24 rounded border border-cyan-400 bg-slate-950 px-4 py-3 text-sm font-semibold text-cyan-100 shadow-xl transition-transform focus:translate-y-0"
      >
        Skip to 3D scene editor
      </a>
      <div className="mx-auto flex w-full max-w-none flex-col gap-6">
        <section
          id="scene-editor-main"
          tabIndex={-1}
          aria-labelledby="scene-editor-title"
          className="order-1 flex flex-col scroll-mt-6 rounded-3xl border border-cyan-500/20 bg-slate-900/80 p-4 shadow-[0_0_35px_rgba(34,211,238,0.08)] backdrop-blur-xl"
        >
          <div className="order-1 flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
            <div>
              <p className="text-[10px] uppercase tracking-[0.45em] text-cyan-300">AEGIS DIGITAL TWIN</p>
              <h1 id="scene-editor-title" className="mt-2 text-3xl font-bold text-cyan-200">3D Estate Scene</h1>
              <p className="mt-1 text-sm text-slate-300">Unified view for zones, devices, water systems, waste operations, and robotics in one operating environment.</p>
            </div>
            <div className="flex flex-wrap gap-2">
              <details className="w-full rounded border border-slate-800 px-2 py-1">
                <summary className="min-h-8 cursor-pointer py-1 text-xs text-cyan-100">Camera and transform tools</summary>
                <div className="mt-2 flex flex-wrap gap-2">
              <div role="group" aria-label="Scene interaction mode" className="flex rounded border border-slate-700 p-1">
                {['select', 'pan', 'orbit'].map((mode) => (
                  <button key={mode} type="button" onClick={() => setInteractionMode(mode)} aria-pressed={interactionMode === mode} className={`rounded px-3 py-1.5 text-xs capitalize ${interactionMode === mode ? 'bg-cyan-800 text-white' : 'text-slate-300'}`}>{mode}</button>
                ))}
              </div>
              {(canManageDevices || canManageZones) && sceneEditActive && <div role="group" aria-label="Transform selected object" className="flex items-center rounded border border-slate-700 p-1">
                {['select', 'translate', 'rotate', ...(selectedEntity?.type === 'zone' ? ['scale'] : [])].map((mode) => (
                  <button key={mode} type="button" onClick={() => { setTransformMode(mode); setInteractionMode('select'); }} aria-pressed={transformMode === mode} className={`rounded px-2 py-1.5 text-xs capitalize ${transformMode === mode ? 'bg-emerald-800 text-white' : 'text-slate-300'}`}>{mode === 'translate' ? 'Move' : mode}</button>
                ))}
                <label className="ml-1 flex items-center gap-1 px-2 text-[10px] text-slate-400">Snap ({selectedEntity?.length_unit || 'm'})
                  <select aria-label="Transform grid snap" value={gridSnap} onChange={(event) => setGridSnap(Number(event.target.value))} className="rounded border border-slate-700 bg-slate-950 px-1 py-1 text-xs text-white">
                    {[0.25, 0.5, 1, 5].map((step) => <option key={step} value={step}>{step} m</option>)}
                  </select>
                </label>
              </div>}
              {sceneEditActive && <div role="group" aria-label="Unsaved scene edit history" className="flex items-center gap-1">
                <button type="button" onClick={undoSceneTransform} disabled={!sceneUndo.length} className="rounded border border-slate-700 px-2 py-1.5 text-xs text-slate-200 disabled:opacity-40">Undo</button>
                <button type="button" onClick={redoSceneTransform} disabled={!sceneRedo.length} className="rounded border border-slate-700 px-2 py-1.5 text-xs text-slate-200 disabled:opacity-40">Redo</button>
                {Object.keys(pendingTransforms).length > 0 && <>
                  <button type="button" onClick={saveSceneTransforms} disabled={saving || transformConflict} className="rounded bg-emerald-800 px-2 py-1.5 text-xs text-white disabled:opacity-40">Save edits ({Object.keys(pendingTransforms).length})</button>
                  <button type="button" onClick={discardSceneTransforms} disabled={saving} className="rounded border border-amber-700 px-2 py-1.5 text-xs text-amber-200 disabled:opacity-40">Discard transforms</button>
                </>}
              </div>}
              <div role="group" aria-label="Camera preset" className="flex flex-wrap rounded border border-slate-700 p-1">
                {['home', 'top', 'bottom', 'front', 'back', 'side', 'left', 'isometric', 'geographic', 'estate-overview', 'building-exterior', 'asset-inspector'].map((preset) => (
                  <button
                    key={preset}
                    type="button"
                    onClick={() => {
                      if (['building-exterior', 'asset-inspector'].includes(preset) && liveSelectedEntity) {
                        setCameraFocusTarget(liveSelectedEntity.position);
                        setCameraFocusRadius(Math.max(...(Array.isArray(liveSelectedEntity.size) ? liveSelectedEntity.size : [4, 4, 4]), 1));
                      } else {
                        setCameraFocusTarget(null);
                      }
                      selectCameraPreset(preset);
                    }}
                    aria-pressed={cameraPreset === preset}
                    className={`rounded px-2 py-1.5 text-xs capitalize ${cameraPreset === preset ? 'bg-cyan-800 text-white' : 'text-slate-300'}`}
                  >{preset.replaceAll('-', ' ')}</button>
                ))}
              </div>
              <div role="group" aria-label="Camera zoom controls" className="flex rounded border border-slate-700 p-1">
                <button type="button" aria-label="Zoom out" onClick={() => setZoomLevel((previous) => Math.min(2.2, previous * 1.2))} className="rounded px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800">−</button>
                <button type="button" aria-label="Zoom in" onClick={() => setZoomLevel((previous) => Math.max(0.55, previous / 1.2))} className="rounded px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800">+</button>
                <button type="button" onClick={fitScene} title="Fit all visible zones and assets (0)" className="rounded px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800">Fit scene</button>
                <button type="button" onClick={focusSelectedEntity} disabled={!liveSelectedEntity} title="Center the selected asset in the viewport" className="rounded px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-40">Focus selection</button>
              </div>
                </div>
              </details>
              {(canManageDevices || canManageZones) && !layoutPreview && <button type="button" onClick={toggleEditMode} aria-pressed={editMode} className={`rounded border px-3 py-2 text-sm ${editMode ? 'border-amber-500/50 bg-amber-500/10 text-amber-100' : 'border-slate-700 text-slate-200 hover:border-cyan-600'}`}>{editMode ? 'Exit edit mode' : 'Edit scene'}</button>}
              {canManageDevices && editMode && !layoutPreview && <button type="button" onClick={() => {
                const opening = !showCreateForm;
                setShowCreateForm(opening);
                setCreateKind('sensor');
                setActiveSceneTemplateId('');
                setSceneDraft((previous) => ({ ...previous, placementPosition: null }));
                setPlacementMode(false);
                if (opening) activateWorkspacePanel('properties');
              }} className="rounded border border-cyan-500/40 bg-cyan-500/10 px-3 py-2 text-sm text-cyan-100 hover:bg-cyan-500/20">{showCreateForm ? 'Close form' : 'Add asset'}</button>}
              {canManageZones && editMode && !layoutPreview && <button type="button" onClick={() => {
                setCreateKind('zone');
                setShowCreateForm(true);
                setActiveSceneTemplateId('');
                setSceneDraft((previous) => ({ ...previous, placementPosition: null }));
                setZoneForm({ name: '', description: '', location: '', x: '', y: '', z: '', width: '', height: '', depth: '', spatial_status: 'inferred', coordinate_system: '' });
                setPlacementMode(false);
                activateWorkspacePanel('properties');
              }} className="rounded border border-emerald-700 px-3 py-2 text-sm text-emerald-200 hover:bg-emerald-950/60">Add zone</button>}
              <button type="button" onClick={refreshSceneData} className="rounded border border-slate-700 px-3 py-2 text-sm text-slate-200 hover:border-cyan-600">Refresh</button>
            </div>
          </div>
          {!networkOnline && <p role="alert" className="mt-3 rounded border border-amber-800 bg-amber-950/40 px-3 py-2 text-xs text-amber-200">
            Browser is offline. Persisted scene data and saved views remain available; live refresh and server saves may be unavailable.
          </p>}
          <details className="order-6 mt-3 rounded border border-slate-800 px-3 py-2">
            <summary className="min-h-8 cursor-pointer py-1 text-xs text-cyan-100">Site setup, saved views, and accessibility settings</summary>
            <div className="mt-3 grid gap-2">
          <section aria-label="Customer site layout" className="grid gap-3 border-t border-slate-800 pt-4 xl:grid-cols-[auto_minmax(12rem,1fr)_minmax(12rem,1fr)_minmax(12rem,1fr)_auto] xl:items-end">
            <div className="flex gap-1" role="group" aria-label="Scene view">
              <button type="button" onClick={() => changeSceneView('operations')} aria-pressed={!layoutPreview} disabled={editMode || layoutEditMode} className={`rounded border px-3 py-2 text-xs ${!layoutPreview ? 'border-cyan-700 bg-cyan-950 text-cyan-100' : 'border-slate-700 text-slate-300'} disabled:opacity-50`}>Operational twin</button>
              <button type="button" onClick={() => changeSceneView('layout')} aria-pressed={layoutPreview} disabled={editMode || layoutEditMode || !selectedEstateId} className={`rounded border px-3 py-2 text-xs ${layoutPreview ? 'border-emerald-700 bg-emerald-950 text-emerald-100' : 'border-slate-700 text-slate-300'} disabled:opacity-50`}>Site layout</button>
              {layoutPreview && canManageZones && <button type="button" onClick={toggleLayoutEditMode} aria-pressed={layoutEditMode} className={`rounded border px-3 py-2 text-xs ${layoutEditMode ? 'border-amber-600 bg-amber-950 text-amber-100' : 'border-slate-700 text-slate-300'}`}>{layoutEditMode ? 'Finish layout edit' : 'Edit layout'}</button>}
            </div>
            <label className="text-xs text-slate-400">Customer site
              <select aria-label="Select customer site layout" value={selectedEstateId} onChange={(event) => setSelectedEstateId(event.target.value)} disabled={estateLoading || estateOptions.length === 0} className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white disabled:opacity-50">
                <option value="">{estateOptions.length ? 'Select a site layout' : 'No saved layouts yet'}</option>
                {estateOptions.map((estate) => <option key={estate.id} value={String(estate.id)}>{estate.name}</option>)}
              </select>
            </label>
            <label className="text-xs text-slate-400">Starter blueprint
              <select aria-label="Choose site starter blueprint" value={estateTemplateId} onChange={(event) => setEstateTemplateId(event.target.value)} disabled={!estateBlueprints.length || estateCreating} className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white disabled:opacity-50">
                {estateBlueprints.map((blueprint) => <option key={blueprint.id} value={blueprint.id}>{blueprint.name} · {blueprint.category}</option>)}
              </select>
            </label>
            <label className="text-xs text-slate-400">New site name
              <input aria-label="New site layout name" value={estateNameDraft} onChange={(event) => setEstateNameDraft(event.target.value)} maxLength={255} placeholder="Uses blueprint name if blank" disabled={estateCreating} className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white disabled:opacity-50" />
            </label>
            <div className="flex flex-wrap items-end gap-2">
              <button type="button" onClick={createEstateFromBlueprint} disabled={!canManageZones || !estateBlueprints.length || estateCreating || editMode || layoutEditMode} title={!canManageZones ? 'Zone-management permission is required.' : 'Create a separate customer site from this blueprint.'} className="rounded border border-emerald-700 px-3 py-2 text-sm text-emerald-200 hover:bg-emerald-950/60 disabled:cursor-not-allowed disabled:opacity-40">{estateCreating ? 'Creating…' : 'Create site'}</button>
              <label className="text-xs text-slate-400">Clone name
                <input aria-label="Cloned site layout name" value={estateCloneNameDraft} onChange={(event) => setEstateCloneNameDraft(event.target.value)} maxLength={255} placeholder={selectedEstate?.name ? `${selectedEstate.name} Copy` : 'Copy name'} disabled={!selectedEstateId || estateCreating || editMode || layoutEditMode} className="mt-1 block w-44 rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white disabled:opacity-50" />
              </label>
              <button type="button" onClick={cloneSelectedEstate} disabled={!canManageZones || !selectedEstateId || estateCreating || editMode || layoutEditMode} title={!canManageZones ? 'Zone-management permission is required.' : 'Clone the selected estate with an independent hierarchy.'} className="rounded border border-cyan-700 px-3 py-2 text-sm text-cyan-100 hover:bg-cyan-950/60 disabled:cursor-not-allowed disabled:opacity-40">Clone site</button>
            </div>
            {estateError && <p role="alert" className="text-xs text-rose-300 xl:col-span-5">{estateError}</p>}
            {layoutPreview && <p className="text-xs text-emerald-200 xl:col-span-5">{selectedEstate?.name || 'Site layout'} · {estateNodes.length} hierarchy objects · site-local planning geometry in meters. Select a linked object to inspect its twin reference. Open Operational twin for telemetry, source status, and available controls.</p>}
          </section>
          {scenePerformanceState.low_performance && <p role="status" className="order-6 mt-3 rounded border border-amber-800 bg-amber-950/40 px-3 py-2 text-xs text-amber-200">
            Low-performance mode detected. Visual effects remain reduced and interaction is kept on the same data model.
          </p>}
          <p className="order-6 mt-3 text-xs text-slate-400">Viewport: drag to orbit, wheel to zoom, right-drag to pan; use the axis compass for current orientation. Shortcuts: 0 fit, 1–4 top/front/side/isometric, Numpad 1 front (Ctrl+Numpad 1 back), Numpad 3 right (Ctrl+Numpad 3 left), Numpad 7 top (Ctrl+Numpad 7 bottom), Numpad 2/4/6/8 orbit down/left/right/up in 15° steps, +/− zoom. {layoutPreview ? (layoutEditMode ? 'Layout edit mode is on. Move, rotate, or scale selected nodes; changes remain drafts until saved.' : 'Site layout preview is read-only. Choose Edit layout to transform hierarchy objects.') : (canManageDevices || canManageZones) && (editMode ? 'Edit mode is on. Move/Rotate/Scale changes remain drafts until saved; use Undo/Redo or Discard before saving.' : 'The scene is read-only. Choose Edit scene to create, edit, delete, or spatially transform assets.')}</p>
          <label className="order-6 inline-flex min-h-11 items-center gap-2 text-xs text-slate-300">
            <input type="checkbox" checked={keyboardShortcutsEnabled} onChange={(event) => {
              const enabled = event.target.checked;
              setKeyboardShortcutsEnabled(enabled);
              try {
                window.localStorage.setItem('aegis.scene-keyboard-shortcuts', enabled ? 'on' : 'off');
              } catch {
                // Keep the preference in memory when storage is unavailable.
              }
            }} />
            Scene keyboard shortcuts
          </label>
          <div className="order-6 mt-3 flex flex-wrap items-center gap-2 border-t border-slate-800 pt-3" aria-label="Saved scene views">
            <label htmlFor="saved-scene-view" className="text-xs text-slate-400">Saved views</label>
            <select
              id="saved-scene-view"
              aria-label="Saved scene views"
              value={selectedBookmarkId}
              onChange={(event) => applySceneBookmark(event.target.value)}
              disabled={bookmarksLoading || bookmarkSaving}
              className="min-w-40 rounded border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white disabled:opacity-50"
            >
              <option value="">{bookmarksLoading ? 'Loading views…' : 'Select a saved view'}</option>
              {sceneBookmarks.map((bookmark) => <option key={bookmark.id} value={String(bookmark.id)}>{bookmark.name}</option>)}
            </select>
            <input
              value={bookmarkName}
              onChange={(event) => setBookmarkName(event.target.value)}
              maxLength={80}
              aria-label="Saved view name"
              placeholder="Name this view"
              className="min-w-40 rounded border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
            />
            <button type="button" onClick={() => saveSceneBookmark(false)} disabled={bookmarkSaving || !bookmarkName.trim()} className="rounded border border-cyan-700 px-3 py-2 text-xs text-cyan-100 disabled:opacity-40">{bookmarkSaving ? 'Saving…' : 'Save view'}</button>
            <button type="button" onClick={() => saveSceneBookmark(true)} disabled={bookmarkSaving || !selectedBookmarkId || !bookmarkName.trim()} className="rounded border border-slate-700 px-3 py-2 text-xs text-slate-200 disabled:opacity-40">Update selected</button>
            <button type="button" onClick={deleteSceneBookmark} disabled={bookmarkSaving || !selectedBookmarkId} className="rounded border border-red-900 px-3 py-2 text-xs text-red-200 disabled:opacity-40">Delete</button>
          </div>
            </div>
          </details>
        </section>

        <section aria-label="Scene filters and layers" className="order-3 grid gap-4 rounded-2xl border border-slate-800 bg-slate-900/70 p-4 lg:grid-cols-[minmax(0,2fr)_minmax(16rem,1fr)]">
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-cyan-200">Scene filters</h2>
              <div className="flex items-center gap-3">
                {reducedMotion && <span className="rounded border border-cyan-800 px-2 py-1 text-[10px] text-cyan-200">Reduced motion</span>}
                <span className="text-[10px] text-slate-400">{visibleSceneZones.length} of {sceneZones.length} {layoutPreview ? 'layout objects' : 'zones'} · {visibleAssets.length} of {layoutPreview ? 0 : allAssets.length} assets · last preset {cameraPreset} · {interactionMode} controls · {layoutPreview ? 'blueprint preview' : `snapshot ${lastSceneUpdateAt ? getDataFreshness(lastSceneUpdateAt).label : 'pending'}`} · {viewportProfile.kind} · {networkOnline ? 'online' : 'offline'} · {performanceSample?.frame_rate_fps ? `${performanceSample.frame_rate_fps} FPS` : 'Performance sampling'}{performanceSample?.interaction_latency_ms !== null && performanceSample?.interaction_latency_ms !== undefined ? ` · ${performanceSample.interaction_latency_ms} ms interaction` : ''}</span>
                <button type="button" onClick={resetSceneFilters} className="rounded border border-slate-700 px-2 py-1 text-[10px] text-slate-300 hover:border-cyan-600 hover:text-white">Reset filters</button>
              </div>
            </div>
            <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
              <input value={assetSearch} onChange={(event) => setAssetSearch(event.target.value)} placeholder={layoutPreview ? 'Asset filters unavailable in layout preview' : 'Search name, ID, or type'} aria-label="Filter scene by asset search" disabled={layoutPreview} className="rounded border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white disabled:opacity-50" />
              {[
                ['zoneId', 'All zones', sceneZones.map((zone) => [String(zone.id), zone.name])],
                ['type', 'All asset types', [['robot', 'Robots'], ['sensor', 'Sensors'], ['actuator', 'Actuators']]],
                ['status', 'All statuses', [...new Set(viewAssets.flatMap((asset) => {
                  const status = String(asset.status || 'unknown').toLowerCase();
                  const readingStatus = String(asset.state?.reading_status || '').toLowerCase();
                  return ['warning', 'critical'].includes(readingStatus) ? [status, readingStatus] : [status];
                }))].sort().map((value) => [value, value])],
                ['connectivity', 'All connectivity', [['online', 'Connected'], ['offline', 'Disconnected'], ['unknown', 'Unknown']]],
                ['adapter', 'All adapters', [...new Set(viewAssets.map((asset) => String(asset.adapter_type || 'unknown')))].map((value) => [value, value])],
                ['controlMode', 'All control modes', [...new Set(viewAssets.map((asset) => String(asset.control_mode || 'unknown')))].map((value) => [value, value])],
                ['spatial', 'All positions', [['surveyed', 'Reported / surveyed'], ['inferred', 'Inferred']]],
                ['alerts', 'All alert states', [['active', 'Active alert'], ['clear', 'No active alert']]],
              ].map(([key, defaultLabel, options]) => (
                <select key={key} aria-label={`Filter by ${key}`} value={sceneFilters[key]} disabled={layoutPreview && !['zoneId', 'spatial'].includes(key)} onChange={(event) => setSceneFilters((previous) => ({ ...previous, [key]: event.target.value }))} className="rounded border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white disabled:opacity-50">
                  <option value="all">{defaultLabel}</option>
                  {options.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                </select>
              ))}
            </div>
          </div>
          <div className="space-y-3 border-t border-slate-800 pt-3 lg:border-l lg:border-t-0 lg:pl-4 lg:pt-0">
            <h2 className="text-sm font-semibold text-cyan-200">Visible layers</h2>
            <div className="grid grid-cols-2 gap-2 text-xs text-slate-300">
              {[
                ['zones', 'Zone footprints'],
                ['labels', 'Labels'],
                ['robots', 'Robots'],
                ['sensors', 'Sensors'],
                ['actuators', 'Actuators'],
                ['connections', 'Proximity guides (illustrative)'],
                ['grid', 'Coordinate grid'],
                ['alerts', 'Alert/status overlay'],
                ['telemetry', 'Current sensor readings'],
                ['source', 'Simulation / adapter source'],
              ].map(([key, label]) => (
                <label key={key} className="flex items-center gap-2">
                  <input type="checkbox" checked={layoutPreview && !['zones', 'labels', 'grid'].includes(key) ? false : sceneLayers[key]} disabled={layoutPreview && !['zones', 'labels', 'grid'].includes(key)} onChange={(event) => setSceneLayers((previous) => ({ ...previous, [key]: event.target.checked }))} />
                  <span>{label}</span>
                </label>
              ))}
              <label className="col-span-2 flex items-center justify-between gap-2 text-slate-400">
                <span>Zone label density</span>
                <select aria-label="Zone label density" value={labelDensity} disabled={!sceneLayers.labels} onChange={(event) => setLabelDensity(event.target.value)} className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-white disabled:opacity-50">
                  <option value="selected">Selected zone</option>
                  <option value="all">All zones</option>
                </select>
              </label>
              <label className="flex items-center gap-2 text-slate-500" title="No live camera stream is configured for this tenant.">
                <input type="checkbox" disabled checked={false} aria-label="Camera media layer unavailable" />
                <span>Camera feed · unavailable</span>
              </label>
              <label className={`flex items-center gap-2 ${hasTrailData ? 'text-slate-300' : 'text-slate-500'}`} title={hasTrailData ? 'Recorded asset positions in the selected history window.' : 'No recorded positions are available for the selected asset and time range.'}>
                <input type="checkbox" checked={Boolean(sceneLayers.trails && hasTrailData)} disabled={!hasTrailData} onChange={(event) => setSceneLayers((previous) => ({ ...previous, trails: event.target.checked }))} aria-label={hasTrailData ? 'Historical trail layer' : 'Historical trail layer unavailable'} />
                <span>Historical trail{hasTrailData ? '' : ' · unavailable'}</span>
              </label>
              <label className={`flex items-center gap-2 ${hasCoverageData ? 'text-slate-300' : 'text-slate-500'}`} title={hasCoverageData ? 'Configured sensor coverage radius; not a measured radio or sensing boundary.' : 'No sensor reports a configured coverage_radius_m value.'}>
                <input type="checkbox" checked={Boolean(sceneLayers.coverage && hasCoverageData)} disabled={!hasCoverageData} onChange={(event) => setSceneLayers((previous) => ({ ...previous, coverage: event.target.checked }))} aria-label={hasCoverageData ? 'Sensor coverage layer' : 'Sensor coverage layer unavailable'} />
                <span>Configured sensor coverage{hasCoverageData ? '' : ' · unavailable'}</span>
              </label>
              <label className={`flex items-center gap-2 ${hasRouteData ? 'text-slate-300' : 'text-slate-500'}`} title={hasRouteData ? 'Explicit robot-reported route; not a measured trajectory.' : 'No verified device-reported route source is configured for this tenant.'}>
                <input type="checkbox" checked={Boolean(sceneLayers.routes && hasRouteData)} disabled={!hasRouteData} onChange={(event) => setSceneLayers((previous) => ({ ...previous, routes: event.target.checked }))} aria-label={hasRouteData ? 'Reported robot routes layer' : 'Robot routes layer unavailable'} />
                <span>Reported robot routes/tasks{hasRouteData ? '' : ' · unavailable'}</span>
              </label>
              <label className="flex items-center gap-2 text-slate-500" title="Comparison requires paired simulation and physical snapshots for the same asset.">
                <input type="checkbox" disabled checked={false} aria-label="Simulation and live comparison unavailable" />
                <span>Simulation vs live · unavailable</span>
              </label>
            </div>
            <p className="text-[10px] text-slate-500">Coverage is shown only from configured radius metadata; trails use recorded positions in the selected time window; routes require device-reported waypoints. No geometry or paired live/simulation comparison is fabricated.</p>
            <p className="text-[10px] text-slate-500">Tenant {user?.tenant_id ?? 'unknown'} · coordinates in meters · positions retain reported/inferred provenance.</p>
          </div>
        </section>

        {!layoutPreview && <section aria-label="Scene legend and asset sources" className="order-4 grid gap-4 rounded-2xl border border-slate-800 bg-slate-900/70 p-4 md:grid-cols-[1.4fr_1fr]">
          <div>
            <h2 className="text-sm font-semibold text-cyan-200">Asset condition legend</h2>
            <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-2 text-xs text-slate-300">
              {SCENE_STATUS_LEGEND.map((item) => (
                <li key={item.key} className="flex items-center gap-2">
                  <span aria-hidden="true" className={`h-2.5 w-2.5 rounded-full ${item.color}`} />
                  <span>{item.label}</span>
                  <span className="font-mono text-slate-500">{sceneStatusCounts[item.key]}</span>
                </li>
              ))}
            </ul>
            <p className="mt-2 text-[10px] text-slate-500">Condition uses device status, with warning/critical sensor readings taking precedence. Text labels accompany color.</p>
          </div>
          <div className="border-t border-slate-800 pt-3 md:border-l md:border-t-0 md:pl-4 md:pt-0">
            <h2 className="text-sm font-semibold text-cyan-200">Configured data sources</h2>
            <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-2 text-xs text-slate-300">
              <li>Software simulated <span className="font-mono text-slate-500">{sceneSourceCounts.simulated}</span></li>
              <li>Configured adapter <span className="font-mono text-slate-500">{sceneSourceCounts.configured}</span></li>
              <li>Source unknown <span className="font-mono text-slate-500">{sceneSourceCounts.unknown}</span></li>
            </ul>
            <p className="mt-2 text-[10px] text-slate-500">Adapter configuration does not prove physical commissioning, device connectivity, or a live reading. Physical verification is shown only when explicitly reported by linked site bindings.</p>
          </div>
        </section>}

        {message && (
          <div className="order-5 rounded-xl border border-cyan-500/30 bg-cyan-500/10 px-4 py-3 text-sm text-cyan-100">
            {message}
          </div>
        )}

        <div className="order-2 grid gap-3">
          <div role="group" aria-label="Scene workspace panels" className="grid grid-cols-3 gap-2 lg:hidden">
            {[
              ['viewport', 'Viewport', 'scene-viewport-panel'],
              ['outliner', 'Outliner', 'scene-outliner-panel'],
              ['properties', 'Properties', 'scene-properties'],
            ].map(([panel, label, panelId]) => <button
              key={panel}
              id={`scene-workspace-tab-${panel}`}
              type="button"
              aria-pressed={workspacePanel === panel}
              aria-controls={panelId}
              onClick={() => setWorkspacePanel(panel)}
              className={`min-h-11 rounded border px-3 py-2 text-xs focus-visible:outline-2 focus-visible:outline-cyan-400 ${workspacePanel === panel ? 'border-cyan-600 bg-cyan-950 text-cyan-100' : 'border-slate-700 bg-slate-900 text-slate-300'}`}
            >{label}</button>)}
          </div>
          <div className="grid items-stretch gap-3 lg:grid-cols-[minmax(0,1fr)_20rem] xl:grid-cols-[17rem_minmax(0,1fr)_20rem]">
            <aside id="scene-outliner-panel" aria-label="Scene outliner" className={`${workspacePanel === 'outliner' ? 'flex' : 'hidden xl:flex'} h-[65vh] min-h-105 max-h-225 flex-col overflow-hidden rounded-2xl border border-slate-800 bg-slate-900/80 p-3 xl:h-[74vh]`}>
              <div className="flex items-center justify-between gap-2">
                <div>
                  <h2 className="text-sm font-semibold text-cyan-100">Scene outliner</h2>
                  <p className="text-[10px] text-slate-500">{filteredOutlinerEntities.length} objects · select to focus</p>
                </div>
                {sceneEditActive && selectedEntity && <span className="rounded border border-amber-700/70 px-2 py-1 text-[9px] uppercase tracking-wide text-amber-200">Edit mode</span>}
              </div>
              <label className="mt-3 block text-[10px] text-slate-400">
                Find object
                <input
                  aria-label="Search scene objects"
                  type="search"
                  value={outlinerQuery}
                  onChange={(event) => setOutlinerQuery(event.target.value)}
                  placeholder="Name, type, or device ID"
                  className="mt-1 block min-h-11 w-full rounded border border-slate-700 bg-slate-950 px-2 py-2 text-xs text-white placeholder:text-slate-600"
                />
              </label>
              <ul aria-label="Scene objects" className="mt-2 min-h-20 flex-1 space-y-1 overflow-y-auto overscroll-contain">
                {filteredOutlinerEntities.map((entity) => {
                  const selected = selectedEntity?.type === entity.type
                    && String(selectedEntity?.id) === String(entity.id);
                  const hidden = Boolean(entity.hidden || entity.node_metadata?.hidden);
                  const objectKind = entity.node_type || entity.type || entity.location || 'object';
                  return (
                    <li key={`${entity.type}:${entity.id}`}>
                      <button
                        type="button"
                        aria-label={`Select ${entity.name || 'unnamed object'} ${objectKind}`}
                        aria-pressed={selected}
                        onClick={(event) => selectOutlinerEntity(entity, event)}
                        className={`flex min-h-11 w-full items-center justify-between gap-2 rounded px-2 py-1.5 text-left text-xs ${selected ? 'bg-cyan-950 text-cyan-100 ring-1 ring-cyan-600/70' : 'text-slate-300 hover:bg-slate-800'}`}
                      >
                        <span className="min-w-0">
                          <span className="block truncate font-medium">{entity.name || 'Unnamed object'}</span>
                          <span className="block truncate text-[10px] capitalize text-slate-500">{objectKind}{entity.device_id ? ` · ${entity.device_id}` : ''}</span>
                        </span>
                        {hidden && <span className="shrink-0 rounded bg-slate-800 px-1.5 py-0.5 text-[9px] text-slate-400">Hidden</span>}
                      </button>
                    </li>
                  );
                })}
                {!filteredOutlinerEntities.length && <li className="px-2 py-3 text-xs text-slate-500">No objects match this search or the active scene filters.</li>}
              </ul>
              {liveSelectedEntity && (
                <div className="mt-2 space-y-2 border-t border-slate-800 pt-2">
                  <p className="truncate text-xs font-medium text-white" title={liveSelectedEntity.name}>{liveSelectedEntity.name}</p>
                  <div className="flex flex-wrap gap-1.5">
                    <button type="button" onClick={focusSelectedEntity} className="min-h-11 rounded border border-slate-700 px-2 py-1.5 text-[10px] text-slate-200 hover:border-cyan-700">Focus · F</button>
                    {layoutPreview && layoutEditMode && canManageZones && liveSelectedEntity.estate_node_id && <>
                      <button type="button" onClick={renameSelectedEstateNode} disabled={saving} className="min-h-11 rounded border border-slate-700 px-2 py-1.5 text-[10px] text-slate-200 disabled:opacity-40">Rename</button>
                      <button type="button" onClick={duplicateSelectedEstateNode} disabled={saving} className="min-h-11 rounded border border-cyan-800 px-2 py-1.5 text-[10px] text-cyan-100 disabled:opacity-40">Duplicate</button>
                      <button type="button" onClick={toggleSelectedEstateNodeVisibility} disabled={saving} className="min-h-11 rounded border border-slate-700 px-2 py-1.5 text-[10px] text-slate-200 disabled:opacity-40">{liveSelectedEntity.hidden ? 'Show' : 'Hide'}</button>
                      <button type="button" onClick={deleteSelectedEstateNode} disabled={saving} className="min-h-11 rounded border border-red-900 px-2 py-1.5 text-[10px] text-red-200 disabled:opacity-40">Delete</button>
                    </>}
                    {!layoutPreview && sceneEditActive && !liveSelectedEntity.domain_resource && (liveSelectedEntity.type === 'zone' ? canManageZones : canManageDevices) && <>
                      <button type="button" onClick={openSelectedProperties} disabled={saving} className="min-h-11 rounded border border-cyan-800 px-2 py-1.5 text-[10px] text-cyan-100 disabled:opacity-40">Edit properties</button>
                      <button type="button" onClick={deleteSelected} disabled={saving} className="min-h-11 rounded border border-red-900 px-2 py-1.5 text-[10px] text-red-200 disabled:opacity-40">Delete</button>
                    </>}
                  </div>
                  {sceneEditActive && <p className="text-[9px] text-slate-500">W Move · E Rotate · R Scale zones · Delete removes · Esc deselects</p>}
                </div>
              )}
            </aside>
            <div id="scene-viewport-panel" className={`${workspacePanel === 'viewport' ? 'block' : 'hidden lg:block'} overflow-hidden rounded-3xl border border-slate-800 bg-slate-900/80 p-3 shadow-2xl shadow-slate-950/30`}>
              <div className="h-[74vh] min-h-105 max-h-225">
                <EstateScene
                robots={layoutPreview ? [] : sceneRobots}
                sensors={layoutPreview ? [] : sceneSensors}
                actuators={layoutPreview ? [] : sceneActuators}
                zones={visibleSceneZones}
                siteLayout={layoutPreview ? selectedEstate?.layout || null : null}
                selectedEntity={layoutPreview && !layoutEditMode ? null : selectedEntity}
                summaryMode={layoutPreview ? 'layout' : 'operational'}
                viewMode="realworld"
                cameraPreset={cameraPreset}
                cameraOrbit={cameraOrbit}
                cameraRevision={cameraRevision}
                focusTarget={cameraFocusTarget}
                focusRadius={cameraFocusRadius}
                interactionMode={interactionMode}
                transformMode={transformMode}
                gridSnap={gridSnap}
                pendingTransforms={pendingTransforms}
                placementMode={layoutPreview ? false : placementMode}
                placementKind={createKind}
                placementPosition={placementPosition}
                placementSize={[
                  Number(zoneForm.width) || 10,
                  Number(zoneForm.height) || 4,
                  Number(zoneForm.depth) || 10,
                ]}
                onViewportPlace={placeAtViewportPoint}
                canTransform={Boolean(
                  sceneToken && !saving && !selectedEntity?.domain_resource && (layoutPreview
                    ? layoutEditMode && canManageZones && selectedEntity?.type === 'zone'
                      && (!selectedEntity?.canonical_twin_id || (
                        canManageDevices
                        && estateBindings.some((binding) => (
                          String(binding.estate_node_id) === String(selectedEntity.estate_node_id)
                          && binding.state === 'bound'
                          && binding.last_updated
                        ))
                      ))
                    : editMode && (selectedEntity?.type === 'zone' ? canManageZones : canManageDevices))
                )}
                onTransformCommit={stageSceneTransform}
                zoomLevel={zoomLevel}
                layers={layoutPreview ? { ...sceneLayers, robots: false, sensors: false, actuators: false, connections: false, alerts: false, telemetry: false, source: false, trails: false, coverage: false, routes: false } : sceneLayers}
                historicalTrail={layoutPreview ? [] : selectedTrail}
                labelDensity={labelDensity}
                lightIntensity={1.1}
                autoRotate={false}
                onEntitySelect={layoutPreview
                  ? layoutEditMode ? (entity, event) => {
                    const nodeIndex = estateNodes.findIndex((node) => String(node.id) === String(entity.estate_node_id));
                    if (nodeIndex >= 0) {
                      selectLayoutNode(estateNodes[nodeIndex], nodeIndex, event);
                      activateWorkspacePanel('properties');
                    }
                  } : () => {}
                  : (entity) => {
                    if (selectedEntity?.type === entity?.type && String(selectedEntity?.id) === String(entity?.id)) return;
                    if (!confirmLeaveSelectedEditor()) return;
                    setSelectedEntity(normalizeEntity(entity, entity?.type || 'sensor'));
                    activateWorkspacePanel('properties');
                  }}
                onPerformanceSample={handlePerformanceSample}
                />
              </div>
            </div>
            <aside id="scene-properties" aria-label="Scene properties" className={`${workspacePanel === 'properties' ? 'flex' : 'hidden lg:flex'} h-[65vh] min-h-105 max-h-225 flex-col gap-3 overflow-y-auto rounded-2xl border border-slate-800 bg-slate-900/80 p-3 xl:h-[74vh]`}>
              <div>
                <h2 className="text-sm font-semibold text-cyan-100">Scene properties</h2>
                <p className="text-[10px] text-slate-500">{layoutPreview ? 'Site layout · meters and degrees' : 'Operational twin properties'}</p>
              </div>
              {editMode && showCreateForm && !layoutPreview
                ? renderSceneCreateForm()
                : liveSelectedEntity ? <>
                <div className="border-b border-slate-800 pb-2">
                  <p className="truncate text-sm font-medium text-white">{liveSelectedEntity.name}</p>
                  <p className="mt-1 text-[10px] capitalize text-slate-500">{liveSelectedEntity.node_type || liveSelectedEntity.type} · {liveSelectedEntity.spatial_status || 'inferred'}</p>
                </div>
                {!layoutPreview && liveSelectedEntity.type === 'zone' && !editingSelected && (() => {
                  const position = normalizePosition(liveSelectedEntity);
                  const dimensions = normalizeSize(liveSelectedEntity);
                  return <section aria-label="Selected zone details" className="space-y-2 rounded border border-slate-700 bg-slate-950/40 p-3">
                    <h3 className="text-xs font-semibold uppercase text-slate-200">Zone details</h3>
                    <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-[10px]">
                      <dt className="text-slate-500">Location</dt><dd className="text-slate-300">{liveSelectedEntity.location || 'Not specified'}</dd>
                      <dt className="text-slate-500">Description</dt><dd className="text-slate-300">{liveSelectedEntity.description || 'No description'}</dd>
                      <dt className="text-slate-500">Assets assigned</dt><dd className="text-slate-300">{selectedZoneAssets.length}</dd>
                      <dt className="text-slate-500">Position ({liveSelectedEntity.length_unit || 'm'})</dt><dd className="text-slate-300">{position.map((value) => Number(value || 0).toFixed(1)).join(', ')}</dd>
                      <dt className="text-slate-500">Size ({liveSelectedEntity.length_unit || 'm'})</dt><dd className="text-slate-300">{dimensions.map((value) => Number(value || 0).toFixed(1)).join(' × ')}</dd>
                      <dt className="text-slate-500">Coordinates</dt><dd className="text-slate-300">{liveSelectedEntity.coordinate_system || 'estate-local-y-up'}</dd>
                    </dl>
                  </section>;
                })()}
                {layoutPreview && liveSelectedEntity.estate_node_id && <>
                  {liveSelectedEntity.canonical_twin_id && <div role={selectedEstateBinding?.state === 'bound' ? 'status' : 'alert'} className="rounded border border-cyan-900 bg-cyan-950/30 p-2 text-[10px] text-cyan-100">
                    {selectedEstateBinding?.state === 'bound'
                      ? `Linked twin ${selectedEstateBinding.canonical_twin_id}. Spatial edits sync to the twin; no device command is sent.`
                      : `Linked twin ${liveSelectedEntity.canonical_twin_id} is unavailable. Refresh site bindings before editing its position.`}
                    {selectedEstateBinding?.state === 'bound' && <span className="mt-1 block text-slate-400">
                      {selectedEstateBinding.source} · {selectedEstateBinding.freshness} · {selectedEstateBinding.verification}
                    </span>}
                  </div>}
                  {layoutEditMode && <form onSubmit={stageLayoutNodeTransform} className="grid gap-2">
                    <fieldset disabled={saving || !canManageZones || !linkedTwinSpatialSyncReady || liveSelectedEntity.locked} className="grid gap-2 disabled:opacity-50">
                      {[
                        ['x', 'Position X (m)'], ['y', 'Position Y (m)'], ['z', 'Position Z (m)'],
                        ['width', 'Width (m)'], ['height', 'Height (m)'], ['depth', 'Depth (m)'],
                        ['rotation_x', 'Rotation X (°)'], ['rotation_y', 'Rotation Y (°)'], ['rotation_z', 'Rotation Z (°)'],
                      ].map(([field, label]) => <label key={field} className="text-[10px] text-slate-400">{label}
                        <input
                          type="number"
                          step="any"
                          value={layoutNodeDraft[field]}
                          onChange={(event) => setLayoutNodeDraft((previous) => ({ ...previous, [field]: event.target.value }))}
                          className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-2 py-2 text-xs text-white"
                        />
                      </label>)}
                    </fieldset>
                    <button
                      type="submit"
                      disabled={saving || !canManageZones || !linkedTwinSpatialSyncReady || liveSelectedEntity.locked}
                      className="min-h-10 rounded border border-cyan-700 px-3 py-2 text-xs text-cyan-100 hover:bg-cyan-950 disabled:cursor-not-allowed disabled:opacity-40"
                    >Stage transform</button>
                    {Object.keys(pendingTransforms).length > 0 && <>
                      <button type="button" onClick={saveSceneTransforms} disabled={saving || transformConflict} className="min-h-10 rounded bg-emerald-800 px-3 py-2 text-xs text-white disabled:opacity-40">Save edits ({Object.keys(pendingTransforms).length})</button>
                      <button type="button" onClick={discardSceneTransforms} disabled={saving} className="min-h-10 rounded border border-amber-700 px-3 py-2 text-xs text-amber-200 disabled:opacity-40">Discard transforms</button>
                    </>}
                  </form>}
                </>}
                {!layoutPreview && !liveSelectedEntity.domain_resource && (canManageDevices || canManageZones) && (editingSelected
                  ? renderSelectedPropertyEditor()
                  : <button
                    type="button"
                    onClick={openSelectedProperties}
                    disabled={saving}
                    className="min-h-10 rounded border border-cyan-800 px-3 py-2 text-xs text-cyan-100 disabled:opacity-40"
                  >{sceneEditActive ? 'Edit full properties' : 'Edit full properties (enable scene editing)'}</button>)}
                {!layoutPreview && liveSelectedEntity.domain_resource && <section aria-label="Configured water and waste asset" className="space-y-3 rounded border border-cyan-900 bg-cyan-950/20 p-3">
                  <div>
                    <h3 className="text-xs font-semibold uppercase text-cyan-100">{liveSelectedEntity.domain_resource.category}</h3>
                    <p className="mt-1 text-[10px] text-slate-400">Configured record · inferred display placement · no live telemetry or physical connection</p>
                  </div>
                  <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-[10px]">
                    {Object.entries(liveSelectedEntity.domain_resource.fields || {}).map(([label, value]) => <Fragment key={label}>
                      <dt className="text-slate-500">{label}</dt><dd className="text-slate-300">{value}</dd>
                    </Fragment>)}
                    <dt className="text-slate-500">Location</dt><dd className="text-slate-300">{liveSelectedEntity.domain_resource.location || 'Not specified'}</dd>
                  </dl>
                  <a href={liveSelectedEntity.domain_resource.page} className="inline-flex min-h-10 items-center rounded border border-cyan-800 px-3 py-2 text-xs text-cyan-100 hover:bg-cyan-950">Edit in {liveSelectedEntity.domain_resource.domain} dashboard</a>
                </section>}
                {!layoutPreview && !liveSelectedEntity.domain_resource && liveSelectedEntity.type !== 'zone' && <section aria-label="Selected asset operations" className="space-y-3 rounded border border-slate-700 bg-slate-950/40 p-3">
                  <h3 className="text-xs font-semibold uppercase text-slate-200">Operational status</h3>
                  <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-[10px]">
                    <dt className="text-slate-500">Device ID</dt><dd className="break-all text-slate-300">{liveSelectedEntity.device_id || 'Unavailable'}</dd>
                    <dt className="text-slate-500">Status</dt><dd className="capitalize text-slate-300">{liveSelectedEntity.status || 'unknown'}</dd>
                    <dt className="text-slate-500">Data source</dt><dd className="capitalize text-slate-300">{getSceneSource(liveSelectedEntity)}</dd>
                    <dt className="text-slate-500">Adapter</dt><dd className="capitalize text-slate-300">{liveSelectedEntity.adapter_type || 'unknown'}</dd>
                    <dt className="text-slate-500">Data freshness</dt><dd className="text-slate-300">{selectedFreshness?.label || 'Unknown'}</dd>
                    <dt className="text-slate-500">Control mode</dt><dd className="capitalize text-slate-300">{liveSelectedEntity.control_mode || 'unknown'}</dd>
                    <dt className="text-slate-500">Position</dt><dd className="text-slate-300">{liveSelectedEntity.position_inferred ? 'Inferred' : liveSelectedEntity.spatial_status || 'Configured'}</dd>
                  </dl>
                  {(liveSelectedEntity.type === 'robot' || liveSelectedEntity.type === 'actuator') && <div className="space-y-2 border-t border-slate-800 pt-2">
                    <p role="status" className={commandUnavailableReason ? 'text-[10px] text-amber-300' : 'text-[10px] text-emerald-300'}>
                      {commandUnavailableReason || 'Safety checks passed; manual control is available.'}
                    </p>
                    <div role="group" aria-label="Manual control commands" className="grid grid-cols-2 gap-2">
                      {(liveSelectedEntity.type === 'robot' ? ['start', 'stop', 'reset'] : ['on', 'off', 'open', 'close']).map((command) => <button
                        key={command}
                        type="button"
                        disabled={commandPending || Boolean(commandUnavailableReason)}
                        title={commandUnavailableReason || undefined}
                        onClick={() => sendSelectedCommand(command)}
                        className="min-h-11 rounded border border-cyan-700/70 px-3 py-2 text-xs capitalize text-cyan-100 hover:bg-cyan-950 disabled:cursor-not-allowed disabled:opacity-50"
                      >{commandPending ? 'Sending…' : command}</button>)}
                    </div>
                    {commandFeedback && <p role="status" className="text-xs text-slate-300">{commandFeedback}</p>}
                    {liveSelectedEntity.state?.last_command_delivery && <div className="rounded border border-slate-800 p-2 text-[10px]">
                      <p className="font-semibold uppercase text-slate-300">Latest command receipt</p>
                      <p className="mt-1 text-slate-200">{liveSelectedEntity.state.last_command_delivery.confirmed ? 'Confirmed by adapter' : liveSelectedEntity.state.last_command_delivery.accepted ? 'Accepted; confirmation pending' : 'Not confirmed'}</p>
                      {liveSelectedEntity.state.last_command_delivery.message && <p className="text-slate-400">{liveSelectedEntity.state.last_command_delivery.message}</p>}
                      <p className="text-slate-500">{liveSelectedEntity.state.last_command_delivery.acknowledged_at ? `Acknowledged ${new Date(liveSelectedEntity.state.last_command_delivery.acknowledged_at).toLocaleString()}` : 'Acknowledgment time unavailable'}</p>
                    </div>}
                    {canReadAudit && <a href="#scene-command-history" className="inline-flex min-h-11 items-center text-xs text-cyan-200 underline underline-offset-2">View command and interlock history ({commandHistoryLoading ? 'loading' : deviceCommandHistory.length})</a>}
                  </div>}
                </section>}
              </> : <p className="text-xs text-slate-500">Select an object in the outliner or viewport to inspect and edit it, or add an asset while edit mode is active.</p>}
            </aside>
          </div>

          {selectedEstateId && <div className="mt-4">
            <MapContextPanel
              reference={estateCoordinateReference}
              nodes={estateNodes}
              selectedNodeId={selectedEstateNodeIds[0] || null}
              onNodeSelect={(node) => {
                const index = estateNodes.findIndex((item) => String(item.id) === String(node.id));
                if (index >= 0) selectLayoutNode(node, index);
              }}
            />
          </div>}

          <aside className="grid gap-6 xl:grid-cols-3">
            {layoutPreview ? <section aria-label="Site hierarchy" className="space-y-3 border-b border-slate-800 pb-5 xl:col-span-3">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h2 className="text-lg font-semibold text-cyan-200">Site hierarchy</h2>
                  <p className="text-xs text-slate-500">Blueprint {selectedEstate?.layout?.blueprint?.id || 'custom'} · version {selectedEstate?.layout?.blueprint?.version || 'not versioned'} · all coordinates are site-local planning values.</p>
                  {estateCategories.length > 0 && <div className="mt-2 flex flex-wrap gap-2" aria-label="Custom hierarchy categories">{estateCategories.map((category) => <span key={category.id} title={category.node_types.join(', ') || 'No node types'} className="rounded border border-cyan-800 bg-cyan-950/40 px-2 py-1 text-[10px] text-cyan-100">{category.name}</span>)}</div>}
                </div>
                {layoutEditMode && <div className="flex gap-2" role="group" aria-label="Hierarchy node actions">
                  <button type="button" onClick={renameSelectedEstateNode} disabled={saving || !liveSelectedEntity?.estate_node_id} className="rounded border border-slate-700 px-2 py-1.5 text-xs text-slate-200 disabled:opacity-40">Rename</button>
                  <button type="button" onClick={duplicateSelectedEstateNode} disabled={saving || !liveSelectedEntity?.estate_node_id} className="rounded border border-cyan-700 px-2 py-1.5 text-xs text-cyan-100 disabled:opacity-40">Duplicate</button>
                  <button type="button" onClick={toggleSelectedEstateNodeVisibility} disabled={saving || !liveSelectedEntity?.estate_node_id} className="rounded border border-slate-700 px-2 py-1.5 text-xs text-slate-200 disabled:opacity-40">{liveSelectedEntity?.hidden ? 'Show' : 'Hide'}</button>
                  <button type="button" onClick={toggleSelectedEstateNodeLock} disabled={saving || !liveSelectedEntity?.estate_node_id} className="rounded border border-amber-700 px-2 py-1.5 text-xs text-amber-100 disabled:opacity-40">{liveSelectedEntity?.locked ? 'Unlock' : 'Lock'}</button>
                  <button type="button" onClick={deleteSelectedEstateNode} disabled={saving || !liveSelectedEntity?.estate_node_id} className="rounded border border-red-900 px-2 py-1.5 text-xs text-red-200 disabled:opacity-40">Delete</button>
                </div>}
              </div>
              <section aria-label="Scene asset library" className="space-y-2 rounded border border-slate-800 bg-slate-950/40 p-3">
                <div className="flex flex-wrap items-end justify-between gap-3">
                  <div>
                    <h3 className="text-sm font-semibold text-cyan-100">Scene asset library</h3>
                    <p className="text-[10px] text-slate-500">Reviewed source models are distinct from illustrative placeholders and operational twin records.</p>
                  </div>
                  <label className="text-[10px] text-slate-400">Search catalog
                    <input aria-label="Search scene asset catalog" value={sceneAssetQuery} onChange={(event) => setSceneAssetQuery(event.target.value)} className="ml-2 rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-white" />
                  </label>
                </div>
                {previewAsset && <div className="flex items-center gap-3 rounded border border-slate-800 p-2">
                    <SceneAssetPreview
                      assetId={previewAsset.id}
                      assetName={previewAsset.name}
                      modelOrientation={previewAsset.model_orientation}
                    />
                    <div>
                      <p className="text-xs font-medium text-slate-100">3D preview · {previewAsset.name}</p>
                      <p className="text-[10px] text-slate-500">
                        <AssetProvenanceLink href={previewAsset.source_url} label={previewAsset.source} />
                        {' · '}
                        <AssetProvenanceLink href={previewAsset.license_url} label={previewAsset.license} />
                      </p>
                    </div>
                  </div>}
                {assetCatalogLoading ? <p role="status" className="text-xs text-slate-500">Loading scene assets...</p>
                  : visibleSceneCatalogAssets.length ? <ul className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
                    {visibleSceneCatalogAssets.map((asset) => {
                      const dimensions = asset.dimensions_m || {};
                      const requiresTwin = !['building', 'landscape'].includes(asset.category);
                      const compatibleTwins = allAssets.filter((device) => (
                        (asset.supported_kinds || []).includes(String(device.kind || device.type || '').toLowerCase())
                      ));
                      const selectedTwinId = assetTwinBindings[asset.id] || '';
                      const selectedTwinIsCompatible = compatibleTwins.some((device) => (
                        String(device.device_id || device.id) === selectedTwinId
                      ));
                      const canPlace = layoutEditMode && canManageZones && !saving
                        && ['building', 'landscape', 'equipment', 'sensor', 'vehicle'].includes(asset.category)
                        && asset.review_status === 'license-reviewed'
                        && (!requiresTwin || selectedTwinIsCompatible);
                      return <li key={asset.id} className="rounded border border-slate-800 p-2">
                        {asset.thumbnail && <Image
                          src={asset.thumbnail}
                          alt={`${asset.name} thumbnail`}
                          width={240}
                          height={96}
                          unoptimized
                          loading="lazy"
                          className="mb-2 h-24 w-full rounded bg-slate-950 object-contain"
                        />}
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <p className="truncate text-xs font-medium text-slate-100">{asset.name}</p>
                            <p className="text-[10px] text-slate-500">{asset.category} · {asset.review_status}</p>
                          </div>
                          <div className="flex shrink-0 gap-1">
                            {asset.review_status === 'license-reviewed' && <button type="button" onClick={() => setPreviewAssetId(asset.id)} aria-pressed={previewAssetId === asset.id} className="rounded border border-slate-700 px-2 py-1 text-[10px] text-slate-200" aria-label={`Preview ${asset.name}`}>Preview</button>}
                            {layoutEditMode && <button type="button" onClick={() => addCatalogAsset(asset)} disabled={!canPlace} className="rounded border border-cyan-800 px-2 py-1 text-[10px] text-cyan-100 disabled:cursor-not-allowed disabled:opacity-40">{canPlace ? 'Add to site' : requiresTwin && asset.review_status === 'license-reviewed' ? 'Link twin first' : 'Not reviewed'}</button>}
                          </div>
                        </div>
                        <p className="mt-1 text-[10px] text-slate-400">{asset.description}</p>
                        <p className="mt-1 font-mono text-[10px] text-slate-500">{finiteNumber(dimensions.x, 0)} × {finiteNumber(dimensions.y, 0)} × {finiteNumber(dimensions.z, 0)} m · {asset.format}</p>
                        {requiresTwin && asset.review_status === 'license-reviewed' && <label className="mt-2 block text-[10px] text-slate-400">
                          Link to tenant device
                          <select
                            aria-label={`Twin for ${asset.name}`}
                            value={selectedTwinId}
                            onChange={(event) => setAssetTwinBindings((current) => ({ ...current, [asset.id]: event.target.value }))}
                            className="ml-2 max-w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-[10px] text-white"
                          >
                            <option value="">Choose compatible device</option>
                            {compatibleTwins.map((device) => {
                              const deviceId = String(device.device_id || device.id);
                              return <option key={deviceId} value={deviceId}>{device.name || deviceId} · {deviceId}</option>;
                            })}
                          </select>
                        </label>}
                        <p className="text-[10px] text-slate-500">
                          <AssetProvenanceLink href={asset.source_url} label={asset.source} />
                          {' · '}
                          <AssetProvenanceLink href={asset.license_url} label={asset.license} />
                        </p>
                      </li>;
                    })}
                  </ul> : <p className="text-xs text-slate-500">{sceneAssetQuery ? 'No catalog assets match this search.' : 'No scene assets are available.'}</p>}
                {layoutEditMode && canManageZones && <label className="block max-w-sm text-[10px] text-slate-400">Name for next scene asset instance
                  <input aria-label="Scene asset instance name" value={assetPlacementName} onChange={(event) => setAssetPlacementName(event.target.value)} maxLength={255} placeholder="Uses the catalog name if blank" className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-xs text-white" />
                </label>}
              </section>
              {estateNodes.length ? <ol className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
                {estateNodes.map((node, index) => {
                  const position = node.position || {};
                  const dimensions = node.dimensions || {};
                  const sceneNode = mapEstateNodeToSceneZone(node, index);
                  const selected = selectedEstateNodeIds.includes(String(node.id));
                  return <li key={node.id} style={{ marginLeft: `${getEstateNodeDepth(node, estateNodes) * 12}px` }} className="min-w-0 border-l-2 border-emerald-800 bg-slate-950/40 px-3 py-2">
                    <p className="text-[10px] uppercase text-emerald-300">{node.node_type}</p>
                    <button type="button" disabled={!layoutEditMode} aria-pressed={selected} title={layoutEditMode ? 'Select this node. Ctrl/Cmd toggles selection; Shift selects a range.' : 'Enter layout edit mode to select hierarchy nodes.'} onClick={(event) => selectLayoutNode(node, index, event)} className={`block max-w-full truncate text-left text-sm disabled:cursor-default ${selected ? 'text-amber-200' : 'text-slate-100 enabled:hover:text-cyan-200'}`}>{node.name}</button>
                    <p className="mt-1 font-mono text-[10px] text-slate-500">{finiteNumber(dimensions.x, 0)} × {finiteNumber(dimensions.y, 0)} × {finiteNumber(dimensions.z, 0)} m · {node.metadata?.spatial_status || 'inferred'}</p>
                    <p className="font-mono text-[10px] text-slate-600">({finiteNumber(position.x, 0)}, {finiteNumber(position.y, 0)}, {finiteNumber(position.z, 0)}) · {node.metadata?.coordinate_system || 'site-local'}</p>
                    {node.metadata?.scene_asset && <p className="mt-1 text-[10px] text-cyan-200">Model: {node.metadata.scene_asset.id} · {node.metadata.scene_asset.license} · {node.metadata.scene_asset.review_status}</p>}
                  </li>;
                })}
              </ol> : <p className="text-sm text-slate-500">This blank site has no buildings or zones yet.</p>}
              {layoutEditMode && selectedEstateNodeIds.length > 1 && <p className="text-xs text-cyan-200" aria-live="polite">{selectedEstateNodeIds.length} hierarchy nodes selected</p>}
              {liveSelectedEntity?.estate_node_id && (() => {
                const binding = estateBindings.find((item) => String(item.estate_node_id) === String(liveSelectedEntity.estate_node_id));
                if (!binding) return null;
                return <dl className="grid gap-1 rounded border border-slate-800 p-3 text-xs text-slate-400 md:grid-cols-2" aria-label="Canonical twin binding">
                  <div><dt className="inline">Canonical twin</dt><dd className="ml-2 inline font-mono text-slate-200">{binding.canonical_twin_id}</dd></div>
                  <div><dt className="inline">Source</dt><dd className="ml-2 inline text-slate-200">{binding.source}</dd></div>
                  <div><dt className="inline">Freshness</dt><dd className="ml-2 inline text-slate-200">{binding.freshness}</dd></div>
                  <div><dt className="inline">Verification</dt><dd className="ml-2 inline text-slate-200">{binding.verification}</dd></div>
                </dl>;
              })()}
              {layoutEditMode && liveSelectedEntity?.estate_node_id && <p className="text-xs text-slate-500">
                Use the docked Scene properties panel to stage and save transform changes.
              </p>}
            </section> : <>
            <section className="space-y-3 border-b border-slate-800 pb-5">
              <h2 className="text-lg font-semibold text-cyan-200">{layoutPreview ? 'Operational inventory · not shown' : 'Estate inventory'}</h2>
              {layoutPreview && <p className="text-xs text-slate-500">Telemetry stays in the Operational twin; linked site nodes show their canonical device binding and sync spatial edits when available.</p>}
              {[
                ['Robots', robots.length, '/robots-management'],
                ['Sensors', sensors.length, '/sensors'],
                ['Actuators', actuators.length, '/actuators'],
                ['Water records', domainResources.filter((asset) => asset.domain_resource.domain === 'water').length, '/water-dashboard'],
                ['Waste records', domainResources.filter((asset) => asset.domain_resource.domain === 'waste').length, '/waste-dashboard'],
                [layoutPreview ? 'Layout objects' : 'Zones', layoutPreview ? estateNodes.length : zones.length, layoutPreview ? '/3d-scene' : '/zones'],
              ].map(([label, count, href]) => (
                <Link key={label} href={href} className="flex items-center justify-between border-b border-slate-800/70 py-2 text-sm text-slate-300 hover:text-cyan-200">
                  <span>{label}</span><span className="font-mono">{count}</span>
                </Link>
              ))}
            </section>

            <section className="space-y-3 border-b border-slate-800 pb-5">
              <div className="flex items-center justify-between"><h2 className="text-lg font-semibold text-cyan-200">Scene assets</h2><span className={`text-[10px] uppercase ${liveConnected ? 'text-emerald-300' : 'text-amber-300'}`}>{liveConnected ? 'Stream connected' : 'Polling'}</span></div>
              <ul className="max-h-56 divide-y divide-slate-800 overflow-y-auto">
                {visibleAssets.map((asset) => <li key={`${asset.type}:${asset.id}`}>
                  <button type="button" onClick={() => {
                    if (selectedEntity?.type === asset.type && String(selectedEntity?.id) === String(asset.id)) return;
                    if (!confirmLeaveSelectedEditor()) return;
                    setSelectedEntity(asset);
                    setCommandFeedback('');
                  }} className={`flex w-full items-center justify-between gap-2 py-2 text-left ${String(selectedEntity?.id) === String(asset.id) ? 'text-cyan-200' : 'text-slate-300 hover:text-white'}`}>
                    <span className="min-w-0"><span className="block truncate text-xs">{asset.name}</span><span className="block truncate text-[10px] text-slate-500">{asset.domain_resource ? `${asset.domain_resource.category} · configured` : `${asset.device_id} · ${asset.kind}`}</span></span>
                    <span className={`shrink-0 text-[10px] uppercase ${String(asset.status).toLowerCase() === 'online' ? 'text-emerald-300' : 'text-amber-300'}`}>{asset.status || 'unknown'}</span>
                  </button>
                </li>)}
                {!visibleAssets.length && <li className="py-3 text-xs text-slate-500">No matching assets.</li>}
              </ul>
              <p className="text-[10px] text-slate-500">{layoutPreview ? 'Operational telemetry is hidden in this layout preview.' : lastSceneUpdateAt ? `Last scene snapshot ${lastSceneUpdateAt.toLocaleTimeString()}` : 'Waiting for the first scene snapshot.'}</p>
            </section>

            <section id="scene-inspector" tabIndex={-1} className="scroll-mt-6 space-y-3">
              <h2 className="text-lg font-semibold text-cyan-200">Selected asset</h2>
              {selectedEntity ? (
                <div className="space-y-3 text-sm">
                  <h3 className="font-semibold text-white">{liveSelectedEntity.name}</h3>
                  {editingSelected
                    ? <p role="status" className="text-xs text-cyan-200">Editing in the Scene properties dock beside the viewport.</p>
                    : <>
                  <dl className="space-y-2 text-slate-400">
                    <div className="flex justify-between gap-3"><dt>Kind</dt><dd className="text-slate-200">{liveSelectedEntity.type}</dd></div>
                    {liveSelectedEntity.type !== 'zone' && <div className="flex justify-between gap-3"><dt>Device ID</dt><dd className="text-right font-mono text-slate-200">{liveSelectedEntity.device_id || liveSelectedEntity.id}</dd></div>}
                    <div className="flex justify-between gap-3"><dt>Status</dt><dd className="text-slate-200">{liveSelectedEntity.status || 'Unknown'}</dd></div>
                    <div className="flex justify-between gap-3"><dt>Zone</dt><dd className="text-slate-200">{liveSelectedEntity.zone_id ?? (liveSelectedEntity.layout_zone_name ? `Unassigned · displayed in ${liveSelectedEntity.layout_zone_name}` : 'Unassigned')}</dd></div>
                    <div className="flex justify-between gap-3"><dt>Position</dt><dd className="text-right text-slate-200"><span className="block font-mono">{liveSelectedEntity.position?.map((value) => Number(value).toFixed(1)).join(', ') || 'Unknown'}</span><span className={`text-[10px] ${liveSelectedEntity.position_inferred ? 'text-amber-300' : 'text-emerald-300'}`}>{liveSelectedEntity.position_inferred ? 'Inferred planning position' : 'Reported position'}</span></dd></div>
                    <div className="flex justify-between gap-3"><dt>Spatial frame</dt><dd className="text-right text-slate-200">{liveSelectedEntity.spatial_status === 'surveyed' ? 'Surveyed' : 'Inferred'} · {liveSelectedEntity.coordinate_system || 'local frame'} · {liveSelectedEntity.length_unit || 'm'}</dd></div>
                    <div className="flex justify-between gap-3"><dt>Orientation</dt><dd className="font-mono text-slate-200">{['x', 'y', 'z'].map((axis) => Number(liveSelectedEntity.orientation?.[axis] || 0).toFixed(1)).join('°, ')}°</dd></div>
                    {liveSelectedEntity.type === 'zone' && <div className="flex justify-between gap-3"><dt>Dimensions</dt><dd className="text-right font-mono text-slate-200">{liveSelectedEntity.size?.join(' × ') || 'Dimensions unavailable'} {liveSelectedEntity.length_unit || 'm'}</dd></div>}
                    <div className="flex justify-between gap-3"><dt>Reading / output</dt><dd className="text-slate-200">{liveSelectedEntity.value ?? liveSelectedEntity.state?.value ?? liveSelectedEntity.state?.output ?? liveSelectedEntity.state?.activity ?? 'No live value'}</dd></div>
                    {liveSelectedEntity.type !== 'zone' && <>
                      <div className="flex justify-between gap-3"><dt>Control source</dt><dd className="text-slate-200">{liveSelectedEntity.control_mode || 'unknown'}</dd></div>
                      <div className="flex justify-between gap-3"><dt>Simulation</dt><dd className="text-slate-200">{liveSelectedEntity.simulation_enabled ? 'enabled' : 'paused'}</dd></div>
                      <div className="flex justify-between gap-3"><dt>Adapter / source</dt><dd className="text-right text-slate-200">{liveSelectedEntity.adapter_type || 'unknown'} · {getSceneSource(liveSelectedEntity)}</dd></div>
                      <div className="flex justify-between gap-3"><dt>Scene model</dt><dd className="text-right text-slate-200">{(SCENE_MODEL_OPTIONS[liveSelectedEntity.type] || SCENE_MODEL_OPTIONS.sensor).find((option) => option.value === liveSelectedEntity.scene_model)?.label || 'Procedural fallback'}</dd></div>
                      <div className="flex justify-between gap-3"><dt>Last device update</dt><dd className="text-slate-200">{liveSelectedEntity.last_updated ? new Date(liveSelectedEntity.last_updated).toLocaleString() : 'Unknown'}</dd></div>
                      <div className="flex justify-between gap-3"><dt>Status acknowledged</dt><dd className="text-right text-slate-200">{liveSelectedEntity.state?.last_status_acknowledgment?.acknowledged_at ? new Date(liveSelectedEntity.state.last_status_acknowledgment.acknowledged_at).toLocaleString() : 'No robot status report received'}</dd></div>
                      <div className="flex justify-between gap-3"><dt>Data freshness</dt><dd className={selectedFreshness?.stale ? 'text-amber-300' : 'text-emerald-300'}>{selectedFreshness?.label || 'Unknown'}</dd></div>
                    </>}
                  </dl>
                  {liveSelectedEntity.type !== 'zone' && selectedRecommendations.length > 0 && <section className="space-y-3 rounded border border-amber-800/70 bg-amber-950/10 p-3">
                    <div>
                      <h4 className="text-xs font-semibold uppercase text-amber-200">Evidence-backed recommendations</h4>
                      <p className="mt-1 text-[10px] text-slate-400">Aegis current-state heuristics only; confidence is uncalibrated. Responses do not send commands.</p>
                    </div>
                    {recommendationFeedbackError && <p role="alert" className="text-xs text-rose-300">{recommendationFeedbackError}</p>}
                    {selectedRecommendations.map((item) => {
                      const response = recommendationFeedback[item.recommendation_id];
                      return <article key={item.recommendation_id} className="space-y-2 border-t border-slate-800 pt-2 text-xs">
                        <p className="font-medium text-slate-200">{item.message}</p>
                        <p className="text-slate-400">Expected effect: {item.expected_effect || item.message}</p>
                        <p className="text-slate-500">Uncertainty: not calibrated · heuristic v{item.engine?.version || 'unknown'} · generated {item.generated_at ? new Date(item.generated_at).toLocaleString() : 'time unavailable'}</p>
                        {item.evidence?.map((evidence) => <p key={evidence.input_reference} className="break-all text-slate-500">
                          {evidence.metric}: {evidence.value ?? 'unknown'} {evidence.unit || ''} · sampled {evidence.sampled_at || 'time unavailable'} · evidence {evidence.input_reference || 'reference unavailable'}
                        </p>)}
                        {Array.isArray(item.warnings) && item.warnings.map((warning) => <p key={warning} className="text-amber-300">{warning}</p>)}
                        <p className="text-slate-400">{response ? `Your response: ${response.action}` : 'No response recorded.'}</p>
                        {canControlDevices && <div className="flex flex-wrap gap-2">
                          {['accept', 'reject', 'defer'].map((action) => <button
                            key={action}
                            type="button"
                            disabled={recommendationFeedbackPending}
                            onClick={() => submitSelectedRecommendationFeedback(item, action)}
                            className="rounded border border-slate-600 px-2 py-1 capitalize text-slate-200 hover:border-cyan-600 disabled:opacity-50"
                          >{action}</button>)}
                          {response && <button
                            type="button"
                            disabled={recommendationFeedbackPending}
                            onClick={() => removeSelectedRecommendationFeedback(item.recommendation_id)}
                            className="rounded border border-red-900 px-2 py-1 text-red-300 hover:border-red-600 disabled:opacity-50"
                          >Remove response</button>}
                        </div>}
                      </article>;
                    })}
                    {canControlDevices && <label className="flex items-start gap-2 border-t border-slate-800 pt-2 text-[10px] text-slate-500">
                      <input
                        type="checkbox"
                        checked={recommendationFeedbackConsent}
                        onChange={(event) => setRecommendationFeedbackConsent(event.target.checked)}
                      />
                      <span>Consent to retain evidence snapshots for tenant-scoped offline evaluation for up to 180 days.</span>
                    </label>}
                  </section>}
                  {recommendationFeedbackError && selectedRecommendations.length === 0 && liveSelectedEntity.type !== 'zone' && <p role="alert" className="text-xs text-rose-300">{recommendationFeedbackError}</p>}
                  {liveSelectedEntity.type !== 'zone' && <details className="rounded border border-slate-800 px-3 py-2">
                    <summary className="cursor-pointer text-xs text-cyan-200">Full telemetry and state</summary>
                    <pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap break-all text-[10px] text-slate-300">{JSON.stringify({ state: liveSelectedEntity.state || {}, automation_policy: liveSelectedEntity.automation_policy || {} }, null, 2)}</pre>
                  </details>}
                  {liveSelectedEntity.type !== 'zone' && canReadAudit && <section id="scene-command-history" className="space-y-2 rounded border border-slate-800 p-3">
                    <div className="flex items-baseline justify-between gap-2">
                      <h4 className="text-xs font-semibold uppercase text-slate-300">Command and interlock history</h4>
                      <span className="text-[10px] text-slate-500">{commandHistoryLoading ? 'Loading…' : `${deviceCommandHistory.length} events`}</span>
                    </div>
                    {commandHistoryError && <p role="alert" className="text-xs text-rose-300">{commandHistoryError}</p>}
                    {!commandHistoryError && deviceCommandHistory.length > 0
                      ? <ol className="max-h-36 space-y-2 overflow-y-auto">
                        {deviceCommandHistory.map((entry) => {
                          const detail = entry.details || {};
                          const isInterlock = String(entry.event_type || '').includes('interlock');
                          const description = isInterlock
                            ? `${detail.interlocked ? 'Interlock applied' : 'Interlock cleared'}${detail.interlock_reason ? `: ${detail.interlock_reason}` : ''}`
                            : `Command ${detail.command || 'unknown'} · ${detail.delivery?.confirmed ? 'confirmed' : detail.delivery?.accepted ? 'accepted' : 'not confirmed'}`;
                          return <li key={entry.id} className="border-t border-slate-800 pt-2 text-xs">
                            <p className="text-slate-200">{description}</p>
                            <p className="text-[10px] text-slate-500">
                              {entry.actor_email || 'Unknown actor'} · {entry.created_at ? new Date(entry.created_at).toLocaleString() : 'Time unavailable'}
                            </p>
                          </li>;
                        })}
                      </ol>
                      : !commandHistoryLoading && !commandHistoryError
                        ? <p className="text-xs text-slate-500">No command or interlock audit events are recorded for this asset.</p>
                        : null}
                  </section>}
                  {cameraMediaSelected && <section className="space-y-3 rounded border border-slate-800 p-3">
                    <div>
                      <h4 className="text-xs font-semibold uppercase text-slate-300">Camera media</h4>
                      <p className="mt-1 text-[10px] text-slate-500">Files are stored on the configured local media volume and expire according to backend retention settings.</p>
                    </div>
                    <figure className="overflow-hidden rounded border border-slate-700 bg-slate-950">
                      <div className="relative">
                        <svg viewBox="0 0 640 360" role="img" aria-label="Synthetic CCTV demo preview" className="block aspect-video w-full">
                          <defs>
                            <linearGradient id="scene-camera-sky" x1="0" x2="0" y1="0" y2="1">
                              <stop offset="0%" stopColor="#0f2430" />
                              <stop offset="100%" stopColor="#1f3b3a" />
                            </linearGradient>
                            <pattern id="scene-camera-grid" width="32" height="32" patternUnits="userSpaceOnUse">
                              <path d="M 32 0 L 0 0 0 32" fill="none" stroke="#38bdf8" strokeOpacity="0.08" strokeWidth="1" />
                            </pattern>
                          </defs>
                          <rect width="640" height="360" fill="url(#scene-camera-sky)" />
                          <path d="M0 242 86 165 148 205 232 122 313 213 396 154 489 226 565 171 640 215V360H0Z" fill="#18332e" />
                          <path d="M0 275 120 225 214 270 331 207 449 266 546 221 640 252V360H0Z" fill="#28503b" />
                          <path d="M0 305h640v55H0z" fill="#172322" />
                          <path d="M0 330h640" stroke="#b6a879" strokeOpacity="0.55" strokeDasharray="28 24" strokeWidth="3" />
                          <rect width="640" height="360" fill="url(#scene-camera-grid)" />
                          <g transform="translate(0 0)">
                            <circle cx="142" cy="248" r="10" fill="#dbeafe" />
                            <path d="M142 259v37m-13-24 13 9 14-9m-14 24-12 22m12-22 13 22" fill="none" stroke="#dbeafe" strokeLinecap="round" strokeWidth="6" />
                            <rect x="119" y="229" width="48" height="100" fill="none" stroke="#22d3ee" strokeDasharray="6 4" strokeWidth="2" />
                            {!reducedMotion && <animateTransform attributeName="transform" type="translate" values="0 0; 390 0; 0 0" dur="18s" repeatCount="indefinite" />}
                          </g>
                          <text x="16" y="28" fill="#a5f3fc" fontFamily="monospace" fontSize="13">SYNTHETIC DEMO · NOT LIVE VIDEO</text>
                          <text x="16" y="344" fill="#cbd5e1" fontFamily="monospace" fontSize="12">ESTATE SIMULATION · GENERATED VISUAL</text>
                        </svg>
                        <span className="absolute right-2 top-2 rounded bg-slate-950/85 px-2 py-1 text-[9px] font-semibold uppercase tracking-wide text-cyan-200">Demo only</span>
                      </div>
                      <figcaption className="px-2 py-1.5 text-[10px] text-slate-400">Generated scene preview for UI testing; it is not footage from this camera or a physical device.</figcaption>
                    </figure>
                    {canManageDevices && <form onSubmit={uploadCameraMedia} className="space-y-2">
                      <input type="file" required accept="image/jpeg,image/png,image/webp,video/mp4,video/webm,video/quicktime" onChange={(event) => setCameraMediaFile(event.target.files?.[0] || null)} className="block w-full text-[10px] text-slate-300" />
                      <button type="submit" disabled={!cameraMediaFile || mediaUploading} className="rounded border border-cyan-800 px-3 py-1.5 text-xs text-cyan-200 disabled:opacity-50">{mediaUploading ? 'Uploading...' : 'Upload recording'}</button>
                    </form>}
                    {cameraMedia.length ? <ul className="space-y-2">
                      {cameraMedia.map((media) => <li key={media.id} className="flex items-center justify-between gap-3 text-xs">
                        <span className="min-w-0 truncate text-slate-300">{media.name} · {Math.ceil(media.size_bytes / 1024)} KB</span>
                        <button type="button" onClick={() => downloadCameraMedia(media)} className="shrink-0 text-cyan-200 hover:text-white">Download</button>
                      </li>)}
                    </ul> : <p className="text-xs text-slate-500">No retained recordings for this camera.</p>}
                  </section>}
                  {liveSelectedEntity.type !== 'zone' && <div className="border-t border-slate-800 pt-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h4 className="text-xs font-semibold uppercase text-slate-300">Persisted telemetry</h4>
                      <label className="flex items-center gap-2 text-[10px] text-slate-500">Time range
                        <select aria-label="Telemetry history time range" value={historyRange} onChange={(event) => setHistoryRange(event.target.value)} className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-[10px] text-slate-200">
                          <option value="1h">Last hour</option>
                          <option value="24h">Last 24 hours</option>
                          <option value="7d">Last 7 days</option>
                        </select>
                      </label>
                      <span className="text-[10px] text-slate-500">{historyLoading ? 'Loading history...' : `${selectedHistory.length} samples · ${historyRange} · source recorded per sample`}</span>
                    </div>
                    {selectedHistory.length ? <ol className="mt-2 max-h-36 space-y-1 overflow-y-auto">
                      {selectedHistory.map((sample, index) => <li key={`${sample.time.getTime()}-${index}`} className="flex justify-between gap-3 text-xs">
                        <time className="text-slate-500">{sample.time.toLocaleString()}</time>
                        <span className="text-right">
                          <span className="block font-mono text-slate-200">{sample.value ?? 'No value'} {sample.unit}</span>
                          <span className="block text-[10px] text-slate-500">{sample.source || 'source unknown'}{sample.position ? ` · position ${sample.position.map((coordinate) => coordinate.toFixed(2)).join(', ')} ${liveSelectedEntity.length_unit || 'm'}` : ''}</span>
                        </span>
                      </li>)}
                    </ol> : <p className="mt-2 text-xs text-slate-500">{historyLoading ? 'Loading durable snapshots...' : 'No telemetry snapshots have been retained for this asset yet.'}</p>}
                  </div>}
                  {liveSelectedEntity.type !== 'zone'
                    && liveSelectedEntity.adapter_type === 'simulation'
                    && (canManageDevices || canControlDevices)
                    && !editingSelected
                    && <section className="space-y-3 rounded border border-violet-800/60 bg-violet-950/10 p-3">
                      <div>
                        <h4 className="text-xs font-semibold uppercase text-violet-200">Software simulation</h4>
                        <p className="mt-1 text-[10px] text-slate-400">This is editable demo data. Values are synthetic and do not come from or control physical hardware.</p>
                      </div>
                      {liveSelectedEntity.type === 'sensor' && canManageDevices && <form onSubmit={saveSimulationReading} className="space-y-2">
                        <div className="grid grid-cols-2 gap-2">
                          <label className="text-[10px] uppercase text-slate-500">Reading
                            <input
                              aria-label="Simulated reading value"
                              type="number"
                              step="any"
                              required
                              value={simulationReadingDraft.value}
                              onChange={(event) => setSimulationReadingDraft((previous) => ({ ...previous, value: event.target.value }))}
                              className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-xs text-white"
                            />
                          </label>
                          <label className="text-[10px] uppercase text-slate-500">Unit
                            <input
                              aria-label="Simulated reading unit"
                              type="text"
                              maxLength={50}
                              required
                              value={simulationReadingDraft.unit}
                              onChange={(event) => setSimulationReadingDraft((previous) => ({ ...previous, unit: event.target.value }))}
                              className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-xs text-white"
                            />
                          </label>
                        </div>
                        <button type="submit" disabled={saving} className="rounded border border-violet-700 px-3 py-1.5 text-xs text-violet-100 hover:bg-violet-950 disabled:opacity-50">
                          {saving ? 'Saving reading…' : 'Save simulated reading'}
                        </button>
                      </form>}
                      {canControlDevices && <button
                        type="button"
                        disabled={simulationPending}
                        onClick={advanceSimulation}
                        className="rounded border border-cyan-800 px-3 py-1.5 text-xs text-cyan-100 hover:bg-cyan-950 disabled:opacity-50"
                      >
                        {simulationPending ? 'Advancing…' : 'Advance all tenant simulations'}
                      </button>}
                    </section>}
                  <div className="flex flex-wrap gap-4">
                    <Link href={selectedEntity.type === 'zone' ? '/zones' : selectedEntity.type === 'robot' ? '/robots-management' : selectedEntity.type === 'actuator' ? '/actuators' : '/sensors'} className="inline-flex text-sm text-cyan-300 hover:text-cyan-100">Open owning page</Link>
                    <Link href={`/audit-logs?search=${encodeURIComponent(String(liveSelectedEntity.device_id || liveSelectedEntity.id))}`} className="inline-flex text-sm text-cyan-300 hover:text-cyan-100">View asset audit trail</Link>
                  </div>
                  </>}
                  {editMode && selectedEntity.type !== 'zone' && canManageDevices && !editingSelected && <div className="flex gap-3 border-t border-slate-800 pt-3"><button type="button" onClick={openSelectedProperties} className="text-xs text-cyan-200 hover:text-white">Edit asset</button><button type="button" onClick={deleteSelected} disabled={saving} className="text-xs text-red-300 hover:text-red-100 disabled:opacity-50">Delete asset</button></div>}
                  {editMode && selectedEntity.type === 'zone' && canManageZones && !editingSelected && <div className="flex gap-3 border-t border-slate-800 pt-3"><button type="button" onClick={openSelectedProperties} className="text-xs text-cyan-200 hover:text-white">Edit zone</button><button type="button" onClick={deleteSelected} disabled={saving} className="text-xs text-red-300 hover:text-red-100 disabled:opacity-50">Delete zone</button></div>}
                  {selectedEntity.type !== 'zone' && canManageDevices && !editingSelected && <section className="space-y-3 border-t border-slate-800 pt-3">
                    {(liveSelectedEntity.type === 'robot' || liveSelectedEntity.type === 'actuator') && <p role="status" className={`text-xs ${commandUnavailableReason ? 'text-amber-300' : 'text-emerald-300'}`}>
                      {commandUnavailableReason || `Safety checks clear. Control authority: ${liveSelectedEntity.control_mode || 'unknown'}.`}
                    </p>}
                    <div className="grid grid-cols-2 gap-2">
                      <label className="text-[10px] uppercase text-slate-500">Control mode<select disabled={saving} value={liveSelectedEntity.control_mode || 'automation'} onChange={(event) => updateSelectedDevice({ control_mode: event.target.value }, `Control mode set to ${event.target.value}.`)} className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-xs text-white"><option value="manual">Manual</option><option value="automation">Automation</option><option value="ai">AI</option></select></label>
                      <label className="text-[10px] uppercase text-slate-500">Simulation<select disabled={saving} value={liveSelectedEntity.simulation_enabled ? 'enabled' : 'paused'} onChange={(event) => updateSelectedDevice({ simulation_enabled: event.target.value === 'enabled' }, `Simulation ${event.target.value}.`)} className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-xs text-white"><option value="enabled">Enabled</option><option value="paused">Paused</option></select></label>
                    </div>
                    <div className="space-y-2 rounded border border-amber-700/40 bg-amber-950/20 p-3">
                      <p className="text-xs font-semibold text-amber-200">Device interlock</p>
                      <p className="text-[11px] text-slate-300">
                        {liveSelectedEntity.interlocked
                          ? `Active${liveSelectedEntity.interlock_reason ? `: ${liveSelectedEntity.interlock_reason}` : ''}`
                          : 'Inactive'}
                        {liveSelectedEntity.interlock_updated_at
                          ? ` · Updated ${new Date(liveSelectedEntity.interlock_updated_at).toLocaleString()}`
                          : ''}
                      </p>
                      {!liveSelectedEntity.interlocked && <label className="block text-[10px] uppercase text-slate-500">
                        Reason
                        <input
                          aria-label="Device interlock reason"
                          maxLength={500}
                          value={interlockReasonDraft}
                          onChange={(event) => setInterlockReasonDraft(event.target.value)}
                          className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-xs text-white"
                          placeholder="Required before applying interlock"
                        />
                      </label>}
                      <button
                        type="button"
                        disabled={interlockPending || (!liveSelectedEntity.interlocked && !interlockReasonDraft.trim())}
                        onClick={() => setSelectedDeviceInterlock(!liveSelectedEntity.interlocked)}
                        className="rounded border border-amber-700/70 px-3 py-1.5 text-xs text-amber-100 hover:bg-amber-950 disabled:opacity-50"
                      >
                        {interlockPending ? 'Updating…' : liveSelectedEntity.interlocked ? 'Clear interlock' : 'Apply interlock'}
                      </button>
                    </div>
                  </section>}
                </div>
              ) : <p className="text-sm text-slate-400">Select an asset in the scene to inspect its current state.</p>}
            </section>
            </>}
          </aside>
        </div>
      </div>
    </div>
  );
}
