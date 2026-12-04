import React, { useRef, useState, useEffect, Suspense, useMemo } from 'react';
import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { Billboard, GizmoHelper, GizmoViewport, Line, OrbitControls, Text, TransformControls, useGLTF } from '@react-three/drei';
import * as THREE from 'three';
import { Box3, Vector3 } from 'three';
import { normalizeRoutePoints, sensorCoverageRadius } from './sceneData';
import { dispatchSceneEntitySelection } from './sceneInteractions';
import RealisticArchitectureAsset from './RealisticArchitectureAsset';
import { KenneyNatureAsset } from './EstateEnvironmentAssets';

const finiteNumber = (value, fallback = 0) => {
  const number = Number(value);
  return Number.isFinite(number) ? number : fallback;
};

const SCENE_MODEL_METADATA = {
  'service-truck': { url: '/assets/polyhaven/covered_car/covered_car.gltf', scale: 3.65 },
  'utility-vehicle': { url: '/models/ToyCar.glb', scale: 1.5 },
  'polyhaven-covered-car': { url: '/assets/polyhaven/covered_car/covered_car.gltf', scale: 3.65 },
  'polyhaven-exterior-aircon-unit': { url: '/assets/polyhaven/exterior_aircon_unit/exterior_aircon_unit.gltf', scale: 1.5 },
  'polyhaven-portable-generator': { url: '/assets/polyhaven/portable_generator/portable_generator.gltf', scale: 0.68 },
  'polyhaven-security-camera-01': {
    url: '/assets/polyhaven/security_camera_01/security_camera_01.gltf',
    scale: 0.46,
    rotation: [-Math.PI / 2, 0, 0],
  },
  'polyhaven-security-camera-02': {
    url: '/assets/polyhaven/security_camera_02/security_camera_02.gltf',
    scale: 0.58,
  },
  'polyhaven-retro-multimeter': {
    url: '/assets/polyhaven/retro_multimeter/retro_multimeter.gltf',
    scale: 0.66,
  },
  'polyhaven-ceiling-fan': {
    url: '/assets/polyhaven/ceiling_fan/ceiling_fan.gltf',
    scale: 1.05,
  },
  'polyhaven-modular-industrial-pipes': {
    url: '/assets/polyhaven/modular_industrial_pipes_01/modular_industrial_pipes_01.gltf',
    scale: 1.15,
  },
};

const REVIEWED_ASSET_MODEL_URLS = {
  'polyhaven-exterior-aircon-unit': '/assets/polyhaven/exterior_aircon_unit/exterior_aircon_unit.gltf',
  'polyhaven-portable-generator': '/assets/polyhaven/portable_generator/portable_generator.gltf',
  'polyhaven-security-camera-01': '/assets/polyhaven/security_camera_01/security_camera_01.gltf',
  'polyhaven-security-camera-02': '/assets/polyhaven/security_camera_02/security_camera_02.gltf',
  'polyhaven-retro-multimeter': '/assets/polyhaven/retro_multimeter/retro_multimeter.gltf',
  'polyhaven-ceiling-fan': '/assets/polyhaven/ceiling_fan/ceiling_fan.gltf',
  'polyhaven-modular-industrial-pipes': '/assets/polyhaven/modular_industrial_pipes_01/modular_industrial_pipes_01.gltf',
  'polyhaven-covered-car': '/assets/polyhaven/covered_car/covered_car.gltf',
};

const DEVICE_TYPE_SCENE_MODELS = {
  sensor: {
    camera: 'polyhaven-security-camera-01',
    cctv: 'polyhaven-security-camera-01',
    perimeter_camera: 'polyhaven-security-camera-01',
    security_camera: 'polyhaven-security-camera-01',
    energy: 'polyhaven-retro-multimeter',
    electricity: 'polyhaven-retro-multimeter',
    energy_consumption: 'polyhaven-retro-multimeter',
    electric_power: 'polyhaven-retro-multimeter',
    power: 'polyhaven-retro-multimeter',
    solar_generation: 'polyhaven-retro-multimeter',
  },
  actuator: {
    air_conditioning: 'polyhaven-exterior-aircon-unit',
    aircon: 'polyhaven-exterior-aircon-unit',
    generator: 'polyhaven-portable-generator',
    backup_generator: 'polyhaven-portable-generator',
    hvac: 'polyhaven-exterior-aircon-unit',
    ceiling_fan: 'polyhaven-ceiling-fan',
    exhaust_fan: 'polyhaven-ceiling-fan',
    fan: 'polyhaven-ceiling-fan',
    ventilation: 'polyhaven-ceiling-fan',
    irrigation_pump: 'polyhaven-modular-industrial-pipes',
    irrigation_valve: 'polyhaven-modular-industrial-pipes',
    nutrient_pump: 'polyhaven-modular-industrial-pipes',
    pump: 'polyhaven-modular-industrial-pipes',
    valve: 'polyhaven-modular-industrial-pipes',
  },
};

function getEffectiveSceneModel(kind, deviceType, sceneModel) {
  if (sceneModel && sceneModel !== 'procedural') return sceneModel;
  const normalizedType = String(deviceType || '').trim().toLowerCase().replace(/[\s-]+/g, '_');
  return DEVICE_TYPE_SCENE_MODELS[kind]?.[normalizedType] || sceneModel || 'procedural';
}

const KENNEY_LANDSCAPE_MODELS = {
  'kenney-oak-tree': 'tree_oak',
  'kenney-pine-tree': 'tree_pineTallA',
  'kenney-large-bush': 'plant_bushLarge',
  'kenney-large-rock': 'rock_largeA',
  'kenney-corn-stage-c': 'crops_cornStageC',
  'kenney-wheat-stage-b': 'crops_wheatStageB',
};

const normalizeVector3 = (value, fallback = [0, 0, 0]) => {
  const safeFallback = [0, 1, 2].map((index) => finiteNumber(fallback[index], 0));

  if (!Array.isArray(value) && (!value || typeof value !== 'object')) {
    return safeFallback;
  }

  return [0, 1, 2].map((index) => {
    const axis = ['x', 'y', 'z'][index];
    const raw = Array.isArray(value) ? value[index] : value[axis];
    const fallbackValue = safeFallback[index] ?? 0;
    return finiteNumber(raw, fallbackValue);
  });
};

const normalizeBuildingSize = (value) => normalizeVector3(value, [6, 2, 6]).map((item, index) => (
  index === 1 ? Math.max(item, 0.2) : Math.max(Math.abs(item), 0.2)
));

const normalizeEntityPosition = (value) => normalizeVector3(value, [0, 0, 0]);
const normalizeEntitySize = (value) => normalizeVector3(value, [1, 1, 1]);
const toDegrees = (radians) => radians * (180 / Math.PI);
const getSiteFootprint = (siteLayout) => {
  const width = finiteNumber(siteLayout?.width_m, 0);
  const depth = finiteNumber(siteLayout?.depth_m, 0);
  if (!(width > 0 && depth > 0 && width <= 1_000_000 && depth <= 1_000_000)) return null;
  const southwestOrigin = siteLayout?.origin === 'southwest_corner';
  const minX = southwestOrigin ? 0 : -width / 2;
  const minZ = southwestOrigin ? 0 : -depth / 2;
  return { width, depth, minX, maxX: minX + width, minZ, maxZ: minZ + depth };
};

export const getCameraFitDistance = ({ bounds, target, direction, aspect, verticalFov }) => {
  const verticalTangent = Math.tan(THREE.MathUtils.degToRad(verticalFov) / 2);
  const horizontalTangent = verticalTangent * aspect;
  const viewDirection = new Vector3(...direction).normalize().negate();
  const right = new Vector3().crossVectors(viewDirection, new Vector3(0, 1, 0));
  if (right.lengthSq() < 1e-8) right.set(1, 0, 0);
  else right.normalize();
  const up = new Vector3().crossVectors(right, viewDirection).normalize();
  const center = new Vector3(...target);
  let distance = 0;

  for (const x of [bounds.minX, bounds.maxX]) {
    for (const y of [bounds.minY, bounds.maxY]) {
      for (const z of [bounds.minZ, bounds.maxZ]) {
        const offset = new Vector3(x, y, z).sub(center);
        const depth = offset.dot(new Vector3(...direction).normalize());
        distance = Math.max(
          distance,
          depth + Math.abs(offset.dot(right)) / horizontalTangent,
          depth + Math.abs(offset.dot(up)) / verticalTangent,
        );
      }
    }
  }

  return Math.max(distance * 1.05, 1);
};

const normalizeDisplayEntities = (items, fallbackSize) => {
  const seen = new Set();
  return (Array.isArray(items) ? items : []).reduce((result, item, index) => {
    const id = String(item?.id ?? item?.device_id ?? `${fallbackSize}-${index}`);
    if (seen.has(id)) return result;
    seen.add(id);
    result.push({
      ...item,
      id,
      position: normalizeEntityPosition(item?.position),
      ...(fallbackSize === 'zone' ? { size: normalizeBuildingSize(item?.size) } : {}),
    });
    return result;
  }, []);
};

function AssetModel({ url, scale, rotation = [0, 0, 0] }) {
  const { scene } = useGLTF(url);
  const model = useMemo(() => {
    const clone = scene.clone(true);
    const bounds = new Box3().setFromObject(clone);
    const size = bounds.getSize(new Vector3());
    const largestDimension = Math.max(size.x, size.y, size.z, 0.001);
    clone.scale.setScalar(1.2 / largestDimension);
    return clone;
  }, [scene]);
  return <primitive object={model} scale={scale} rotation={rotation} dispose={null} />;
}

class SceneModelErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { failed: false };
  }

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error) {
    console.error(`Scene model ${this.props.modelKey} failed to load; using the procedural fallback.`, error);
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <>
        {this.props.fallback}
        <Billboard position={[0, 2, 0]}>
          <Text fontSize={0.14} color="#fde68a" anchorX="center" anchorY="bottom" outlineWidth={0.02} outlineColor="#020617">
            MODEL UNAVAILABLE · PROCEDURAL FALLBACK
          </Text>
        </Billboard>
      </>
    );
  }
}

function ConfiguredSceneModel({ modelKey, fallback }) {
  const metadata = SCENE_MODEL_METADATA[modelKey];
  if (!metadata) return fallback;
  return (
    <SceneModelErrorBoundary key={modelKey} fallback={fallback}>
      <Suspense fallback={fallback}>
        <AssetModel url={metadata.url} scale={metadata.scale} rotation={metadata.rotation || [0, 0, 0]} />
      </Suspense>
    </SceneModelErrorBoundary>
  );
}

function SceneTransform({ entity, selected, canTransform, transformMode, gridSnap, onCommit, children }) {
  const objectRef = useRef(null);
  const changedRef = useRef(false);
  const enabled = canTransform && selected && transformMode !== 'select'
    && (transformMode !== 'scale' || entity.type === 'zone');

  const commitTransform = () => {
    if (!changedRef.current || !objectRef.current) return;
    changedRef.current = false;
    const object = objectRef.current;
    onCommit?.(entity, {
      position: {
        x: object.position.x,
        y: object.position.y,
        z: object.position.z,
      },
      orientation: {
        x: toDegrees(object.rotation.x),
        y: toDegrees(object.rotation.y),
        z: toDegrees(object.rotation.z),
      },
      ...(entity.type === 'zone' && transformMode === 'scale' ? {
        dimensions: {
          width: (entity.size?.[0] || 1) * object.scale.x,
          height: (entity.size?.[1] || 1) * object.scale.y,
          depth: (entity.size?.[2] || 1) * object.scale.z,
        },
      } : {}),
    });
  };

  const object = (
    <group ref={objectRef} position={normalizeEntityPosition(entity.position)} rotation={normalizeEntityPosition(entity.rotation)}>
      {children}
    </group>
  );

  if (!enabled) return object;
  return (
    <TransformControls
      mode={transformMode}
      space="world"
      translationSnap={gridSnap}
      rotationSnap={transformMode === 'rotate' ? Math.PI / 12 : undefined}
      onObjectChange={() => { changedRef.current = true; }}
      onMouseUp={commitTransform}
    >
      {object}
    </TransformControls>
  );
}

function ProceduralBuilding({ size, color, selected, hovered, onClick }) {
  const safeSize = normalizeBuildingSize(size);
  const wallHeight = Math.min(Math.max(safeSize[1], 3), 6);
  const wallThickness = Math.max(Math.min(safeSize[0], safeSize[2]) * 0.025, 0.35);
  const wallColor = selected ? '#5eead4' : hovered ? '#67e8f9' : color;

  return (
    <>
      <mesh position={[0, 0.08, 0]} onClick={onClick} receiveShadow>
        <boxGeometry args={[safeSize[0], 0.16, safeSize[2]]} />
        <meshStandardMaterial color={selected ? '#1d6560' : hovered ? '#356d55' : '#284d3b'} roughness={0.95} metalness={0.02} transparent opacity={selected ? 0.14 : 0.06} depthWrite={false} />
      </mesh>
      {[
        { position: [0, wallHeight / 2, -safeSize[2] / 2], size: [safeSize[0], wallHeight, wallThickness] },
        { position: [0, wallHeight / 2, safeSize[2] / 2], size: [safeSize[0], wallHeight, wallThickness] },
        { position: [-safeSize[0] / 2, wallHeight / 2, 0], size: [wallThickness, wallHeight, safeSize[2]] },
        { position: [safeSize[0] / 2, wallHeight / 2, 0], size: [wallThickness, wallHeight, safeSize[2]] },
      ].map((wall, index) => <mesh key={index} position={wall.position} onClick={onClick} castShadow receiveShadow>
        <boxGeometry args={wall.size} />
        <meshStandardMaterial color={wallColor} transparent opacity={selected ? 0.28 : hovered ? 0.2 : 0.1} roughness={0.72} depthWrite={false} side={THREE.DoubleSide} />
      </mesh>)}
    </>
  );
}

function ProceduralLandscape({ assetId, size, selected, onClick }) {
  const treeHeight = Math.max(size[1], 1);
  if (assetId === 'kenney-large-rock') {
    return (
      <mesh position={[0, treeHeight * 0.42, 0]} scale={[size[0] * 0.45, treeHeight * 0.42, size[2] * 0.45]} castShadow receiveShadow onClick={onClick}>
        <sphereGeometry args={[1, 10, 7]} />
        <meshStandardMaterial color={selected ? '#5eead4' : '#77766e'} roughness={0.96} />
      </mesh>
    );
  }
  if (assetId === 'kenney-large-bush') {
    return (
      <mesh position={[0, treeHeight * 0.42, 0]} scale={[size[0] * 0.45, treeHeight * 0.42, size[2] * 0.45]} castShadow receiveShadow onClick={onClick}>
        <sphereGeometry args={[1, 10, 8]} />
        <meshStandardMaterial color={selected ? '#5eead4' : '#3f7a43'} roughness={0.95} />
      </mesh>
    );
  }
  if (assetId === 'kenney-corn-stage-c' || assetId === 'kenney-wheat-stage-b') {
    const isWheat = assetId === 'kenney-wheat-stage-b';
    const cropHeight = Math.max(size[1], 0.2);
    const leafColor = selected ? '#5eead4' : isWheat ? '#b7a24a' : '#4d8b45';
    return (
      <group onClick={onClick}>
        <mesh position={[0, cropHeight * 0.48, 0]} castShadow receiveShadow>
          <cylinderGeometry args={[0.012, 0.018, cropHeight * 0.96, 5]} />
          <meshStandardMaterial color={isWheat ? '#8a7440' : '#557b37'} roughness={0.92} />
        </mesh>
        {[-1, 1, -1, 1].map((side, index) => (
          <mesh
            key={`leaf-${index}`}
            position={[side * 0.06, cropHeight * (0.25 + (index * 0.14)), 0]}
            rotation={[0, 0, side * -0.35]}
            scale={[0.04, cropHeight * 0.18, 0.025]}
            castShadow
            receiveShadow
          >
            <sphereGeometry args={[1, 6, 5]} />
            <meshStandardMaterial color={leafColor} roughness={0.94} />
          </mesh>
        ))}
        {isWheat && <mesh position={[0, cropHeight * 0.91, 0]} scale={[0.035, cropHeight * 0.11, 0.035]} castShadow>
          <sphereGeometry args={[1, 6, 5]} />
          <meshStandardMaterial color={selected ? '#5eead4' : '#d1b75c'} roughness={0.94} />
        </mesh>}
      </group>
    );
  }
  return (
    <group onClick={onClick}>
      <mesh position={[0, treeHeight * 0.2, 0]} castShadow receiveShadow>
        <cylinderGeometry args={[treeHeight * 0.035, treeHeight * 0.055, treeHeight * 0.4, 8]} />
        <meshStandardMaterial color="#765132" roughness={0.9} />
      </mesh>
      <mesh position={[0, treeHeight * 0.63, 0]} castShadow receiveShadow>
        <coneGeometry args={[Math.max(size[0], size[2]) * 0.42, treeHeight * 0.72, 9]} />
        <meshStandardMaterial color={selected ? '#5eead4' : '#3f7a43'} roughness={0.95} />
      </mesh>
    </group>
  );
}

function ReviewedAssetModel({ url, dimensions, modelOrientation, onClick }) {
  const { scene } = useGLTF(url);
  const targetX = finiteNumber(dimensions[0], 1);
  const targetY = finiteNumber(dimensions[1], 1);
  const targetZ = finiteNumber(dimensions[2], 1);
  const [orientationX, orientationY, orientationZ] = normalizeVector3(modelOrientation)
    .map((value) => (value * Math.PI) / 180);
  const model = useMemo(() => {
    const root = new THREE.Group();
    const orientedModel = new THREE.Group();
    const clone = scene.clone(true);
    orientedModel.rotation.set(orientationX, orientationY, orientationZ);
    orientedModel.add(clone);
    root.add(orientedModel);
    root.updateMatrixWorld(true);

    const bounds = new Box3().setFromObject(root);
    const size = bounds.getSize(new Vector3());
    root.scale.set(
      targetX / Math.max(finiteNumber(size.x, 0), 0.001),
      targetY / Math.max(finiteNumber(size.y, 0), 0.001),
      targetZ / Math.max(finiteNumber(size.z, 0), 0.001),
    );
    root.updateMatrixWorld(true);
    const scaledBounds = new Box3().setFromObject(root);
    const center = scaledBounds.getCenter(new Vector3());
    root.position.set(-finiteNumber(center.x), -finiteNumber(scaledBounds.min.y), -finiteNumber(center.z));
    root.updateMatrixWorld(true);
    return root;
  }, [scene, orientationX, orientationY, orientationZ, targetX, targetY, targetZ]);

  return <primitive object={model} onClick={onClick} />;
}

function ProceduralReviewedAssetFallback({ assetId, size, selected, onClick }) {
  const color = selected ? '#5eead4' : assetId === 'polyhaven-exterior-aircon-unit'
    ? '#cbd5e1'
    : assetId === 'polyhaven-portable-generator' ? '#eab308' : '#64748b';
  return (
    <group onClick={onClick}>
      <mesh position={[0, size[1] / 2, 0]} castShadow receiveShadow>
        <boxGeometry args={size} />
        <meshStandardMaterial color={color} roughness={0.78} />
      </mesh>
      {assetId === 'polyhaven-security-camera-01' && (
        <mesh position={[0, size[1] * 0.6, size[2] * 0.55]} rotation={[Math.PI / 2, 0, 0]} castShadow>
          <cylinderGeometry args={[size[0] * 0.18, size[0] * 0.18, Math.max(size[2] * 0.14, 0.02), 12]} />
          <meshStandardMaterial color="#111827" metalness={0.55} roughness={0.32} />
        </mesh>
      )}
    </group>
  );
}

function Building({
  position,
  size,
  color,
  name,
  spatialStatus,
  lengthUnit,
  selected,
  onClick,
  showLabels,
  showAllLabels,
  sceneAssetId,
  sceneAssetOrientation,
}) {
  const [hovered, setHovered] = useState(false);
  const safePosition = normalizeEntityPosition(position);
  const safeSize = normalizeBuildingSize(size);
  const isFactoryFacade = sceneAssetId === 'modular-factory-facade';
  const kenneyLandscapeFile = KENNEY_LANDSCAPE_MODELS[sceneAssetId];
  const isKenneyLandscape = Boolean(kenneyLandscapeFile);
  const reviewedAssetUrl = REVIEWED_ASSET_MODEL_URLS[sceneAssetId];
  const proceduralFallback = (
    <ProceduralBuilding size={safeSize} color={color} selected={selected} hovered={hovered} onClick={onClick} />
  );
  const landscapeFallback = <ProceduralLandscape assetId={sceneAssetId} size={safeSize} selected={selected} onClick={onClick} />;
  const reviewedAssetFallback = (
    <ProceduralReviewedAssetFallback assetId={sceneAssetId} size={safeSize} selected={selected} onClick={onClick} />
  );

  return (
    <group position={safePosition} onClick={onClick} onPointerEnter={() => setHovered(true)} onPointerLeave={() => setHovered(false)}>
      {selected && (
        <mesh position={[0, 0.18, 0]} rotation={[-Math.PI / 2, 0, 0]}>
          <ringGeometry args={[Math.max(safeSize[0], safeSize[2]) * 0.68, Math.max(safeSize[0], safeSize[2]) * 0.7, 4]} />
          <meshBasicMaterial color="#fef08a" transparent opacity={0.9} side={THREE.DoubleSide} />
        </mesh>
      )}
      {isFactoryFacade ? (
        <SceneModelErrorBoundary key={sceneAssetId} modelKey={sceneAssetId} fallback={proceduralFallback}>
          <Suspense fallback={proceduralFallback}>
            <RealisticArchitectureAsset dimensions={safeSize} onClick={onClick} />
          </Suspense>
        </SceneModelErrorBoundary>
      ) : isKenneyLandscape ? (
        <SceneModelErrorBoundary key={sceneAssetId} modelKey={sceneAssetId} fallback={landscapeFallback}>
          <Suspense fallback={landscapeFallback}>
            <KenneyNatureAsset file={kenneyLandscapeFile} dimensions={safeSize} onClick={onClick} />
          </Suspense>
        </SceneModelErrorBoundary>
      ) : reviewedAssetUrl ? (
        <SceneModelErrorBoundary key={sceneAssetId} modelKey={sceneAssetId} fallback={reviewedAssetFallback}>
          <Suspense fallback={reviewedAssetFallback}>
            <ReviewedAssetModel
              url={reviewedAssetUrl}
              dimensions={safeSize}
              modelOrientation={sceneAssetOrientation}
              onClick={onClick}
            />
          </Suspense>
        </SceneModelErrorBoundary>
      ) : proceduralFallback}
      {showLabels && (showAllLabels || selected) && (
        <Billboard position={[0, Math.max(safeSize[1], 3) + 0.7, safeSize[2] / 2 + 1]}>
          <Text fontSize={selected ? 1.25 : 0.8} color="#f0fdf4" anchorX="center" anchorY="middle" textAlign="center" outlineWidth={0.06} outlineColor="#020617" depthOffset={-10}>
            {`${name || 'Estate zone'}\n${spatialStatus === 'surveyed' ? 'SURVEYED' : 'INFERRED'} · ${lengthUnit || 'm'}`}
          </Text>
        </Billboard>
      )}
      {isFactoryFacade && showLabels && (showAllLabels || selected) && (
        <Billboard position={[0, safeSize[1] + 1.5, 0]}>
          <Text fontSize={0.55} color="#bae6fd" anchorX="center" anchorY="middle" outlineWidth={0.05} outlineColor="#020617">
            POLY HAVEN · CC0 · MODULAR FACADE
          </Text>
        </Billboard>
      )}
      {isKenneyLandscape && showLabels && (showAllLabels || selected) && (
        <Billboard position={[0, safeSize[1] + 1.5, 0]}>
          <Text fontSize={0.55} color="#bbf7d0" anchorX="center" anchorY="middle" outlineWidth={0.05} outlineColor="#020617">
            KENNEY NATURE KIT · CC0
          </Text>
        </Billboard>
      )}
    </group>
  );
}

// Robot Component
function Robot({ position, rotation = [0, 0, 0], status, state = {}, name, selected, onClick, sceneModel = 'procedural' }) {
  const groupRef = useRef();
  const armRef = useRef();
  const robotTime = useRef(0);
  const safePosition = normalizeEntityPosition(position);
  const activity = String(state.activity || 'stationary').toLowerCase();
  const moving = ['patrolling', 'moving', 'working', 'navigating'].includes(activity);

  useFrame((state, delta) => {
    robotTime.current += delta;
    if (groupRef.current) {
      groupRef.current.position.set(...safePosition);
      groupRef.current.rotation.set(...rotation);
    }
    if (armRef.current) {
      armRef.current.rotation.z = moving ? Math.sin(robotTime.current * 3.2) * 0.18 : 0;
      armRef.current.rotation.x = moving ? Math.cos(robotTime.current * 1.8) * 0.1 : 0;
    }
  });

  const normalizedStatus = String(status || '').toLowerCase();
  const statusColor = ['offline', 'disconnected'].includes(normalizedStatus) ? '#64748b'
    : ['critical', 'error'].includes(normalizedStatus) ? '#ef4444'
      : normalizedStatus === 'warning' ? '#f59e0b'
        : normalizedStatus === 'charging' ? '#FF9500'
          : ['online', 'active', 'normal', 'idle', 'secure'].includes(normalizedStatus) ? '#34C759'
            : '#a78bfa';

  const proceduralModel = (
    <group scale={0.42}>
        <mesh castShadow receiveShadow onClick={onClick} onPointerDown={onClick}>
          <cylinderGeometry args={[0.55, 0.72, 1.1, 18]} />
          <meshPhysicalMaterial color={selected ? '#ff66ff' : '#0af0ff'} emissive={selected ? '#ff66ff' : statusColor} emissiveIntensity={selected ? 0.8 : 0.4} roughness={0.15} metalness={0.85} />
        </mesh>
        <mesh position={[0, 0.82, 0]} castShadow receiveShadow>
          <sphereGeometry args={[0.48, 20, 20]} />
          <meshStandardMaterial color="#dbeafe" emissive={statusColor} emissiveIntensity={0.18} metalness={0.12} roughness={0.25} />
        </mesh>
        <mesh position={[0.55, 0.82, 0.05]} castShadow>
          <sphereGeometry args={[0.08, 16, 16]} />
          <meshBasicMaterial color="#f8fafc" transparent opacity={0.9} />
        </mesh>
      <group ref={armRef} position={[0.25, 0.05, 0]}> 
        <mesh castShadow>
          <boxGeometry args={[0.08, 0.3, 0.08]} />
          <meshStandardMaterial color="#dbeafe" metalness={0.45} roughness={0.18} />
        </mesh>
        <mesh position={[0, 0.18, 0]} castShadow>
          <sphereGeometry args={[0.08, 16, 16]} />
          <meshStandardMaterial color="#fde68a" emissive="#facc15" emissiveIntensity={1.1} metalness={0.2} roughness={0.1} />
        </mesh>
      </group>

      <group position={[0, -0.24, 0]}> 
        {[-0.26, 0.26].map((x) => (
          <mesh key={x} position={[x, 0, 0]} castShadow>
            <cylinderGeometry args={[0.12, 0.12, 0.08, 16]} />
            <meshPhysicalMaterial color="#1f2937" roughness={0.35} metalness={0.2} />
          </mesh>
        ))}
      </group>
    </group>
  );

  return (
    <group ref={groupRef} position={safePosition} onClick={onClick} onPointerDown={onClick}>
      {selected && (
        <mesh scale={[1.4, 1.4, 1.4]} rotation={[Math.PI / 2, 0, 0]}>
          <torusGeometry args={[0.55, 0.08, 16, 100]} />
          <meshBasicMaterial color="#ff66ff" transparent opacity={0.4} />
        </mesh>
      )}
      <ConfiguredSceneModel modelKey={sceneModel} fallback={proceduralModel} />
      <mesh position={[0.55, 0.18, 0]}>
        <sphereGeometry args={[0.09, 16, 16]} />
        <meshBasicMaterial color={statusColor} transparent opacity={0.95} />
      </mesh>
      {selected && <Billboard position={[0, 1.15, 0]}><Text fontSize={0.3} color="#e2e8f0" anchorX="center" anchorY="bottom" outlineWidth={0.025} outlineColor="#020617">{name || 'Robot'}</Text></Billboard>}
    </group>
  );
}

// Sensor Node Component
function SensorProceduralModel({ type, color, selected, meshRef }) {
  const activeColor = selected ? '#f0abfc' : color;
  const metalColor = selected ? '#e879f9' : '#94a3b8';
  const normalizedType = String(type || '').toLowerCase();
  const isSoil = normalizedType.includes('soil') || normalizedType.includes('moisture');
  const isFlow = normalizedType.includes('flow');
  const isQuality = normalizedType.includes('water_quality') || normalizedType === 'ph' || normalizedType.includes('chlorine');
  const isEnvironmental = normalizedType.includes('temperature') || normalizedType.includes('humidity');
  const isPressure = normalizedType.includes('pressure');
  const isLight = normalizedType.includes('light') || normalizedType.includes('lux');
  const isMotion = normalizedType.includes('motion') || normalizedType.includes('occupancy');
  const isProximity = normalizedType.includes('proximity') || normalizedType.includes('scanner');
  const isCamera = normalizedType.includes('camera') || normalizedType === 'cctv';
  const isEnergy = normalizedType.includes('energy') || normalizedType.includes('power') || normalizedType.includes('electric');

  if (isSoil) {
    return (
      <group ref={meshRef}>
        <mesh position={[0, 0.24, 0]} castShadow>
          <boxGeometry args={[0.38, 0.25, 0.28]} />
          <meshStandardMaterial color="#365314" emissive={activeColor} emissiveIntensity={0.14} roughness={0.45} />
        </mesh>
        <mesh position={[0, 0.42, 0]}>
          <sphereGeometry args={[0.09, 16, 12]} />
          <meshBasicMaterial color={activeColor} />
        </mesh>
        {[-0.1, 0.1].map((x) => (
          <mesh key={x} position={[x, -0.13, 0]} castShadow>
            <cylinderGeometry args={[0.025, 0.012, 0.48, 10]} />
            <meshStandardMaterial color={metalColor} metalness={0.75} roughness={0.25} />
          </mesh>
        ))}
      </group>
    );
  }

  if (isQuality) {
    return (
      <group ref={meshRef}>
        <mesh position={[0, 0.42, 0]} castShadow>
          <boxGeometry args={[0.3, 0.32, 0.25]} />
          <meshStandardMaterial color="#164e63" emissive={activeColor} emissiveIntensity={0.14} metalness={0.35} roughness={0.35} />
        </mesh>
        <mesh position={[0, 0.18, 0]}>
          <cylinderGeometry args={[0.035, 0.028, 0.28, 12]} />
          <meshPhysicalMaterial color="#67e8f9" transparent opacity={0.72} roughness={0.18} />
        </mesh>
        <mesh position={[0, 0.03, 0]}>
          <sphereGeometry args={[0.055, 12, 12]} />
          <meshBasicMaterial color={activeColor} />
        </mesh>
      </group>
    );
  }

  if (isEnvironmental) {
    return (
      <group ref={meshRef}>
        <mesh position={[0, 0.25, 0]} castShadow>
          <cylinderGeometry args={[0.16, 0.2, 0.55, 16]} />
          <meshStandardMaterial color="#e2e8f0" roughness={0.5} />
        </mesh>
        {[0.08, 0.2, 0.32, 0.44].map((y) => (
          <mesh key={y} position={[0, y, 0]}>
            <cylinderGeometry args={[0.25, 0.25, 0.035, 16]} />
            <meshStandardMaterial color="#cbd5e1" metalness={0.25} roughness={0.45} />
          </mesh>
        ))}
        <mesh position={[0, 0.62, 0]}>
          <sphereGeometry args={[0.055, 12, 12]} />
          <meshBasicMaterial color={activeColor} />
        </mesh>
        <mesh position={[0, -0.15, 0]}>
          <cylinderGeometry args={[0.035, 0.06, 0.32, 12]} />
          <meshStandardMaterial color={metalColor} metalness={0.72} roughness={0.28} />
        </mesh>
      </group>
    );
  }

  if (isProximity) {
    return (
      <group ref={meshRef}>
        <mesh position={[0, 0.3, 0]} castShadow>
          <boxGeometry args={[0.4, 0.34, 0.26]} />
          <meshStandardMaterial color="#1e293b" metalness={0.4} roughness={0.38} />
        </mesh>
        {[-0.11, 0.11].map((x) => (
          <mesh key={x} position={[x, 0.3, 0.145]}>
            <cylinderGeometry args={[0.075, 0.075, 0.05, 16]} />
            <meshStandardMaterial color="#0f172a" metalness={0.62} roughness={0.22} />
          </mesh>
        ))}
        {[-0.11, 0.11].map((x) => (
          <mesh key={`lens-${x}`} position={[x, 0.3, 0.174]}>
            <circleGeometry args={[0.047, 20]} />
            <meshBasicMaterial color={activeColor} />
          </mesh>
        ))}
        <mesh position={[0, -0.05, 0]}>
          <cylinderGeometry args={[0.045, 0.07, 0.34, 12]} />
          <meshStandardMaterial color={metalColor} metalness={0.7} roughness={0.3} />
        </mesh>
      </group>
    );
  }

  if (isFlow) {
    return (
      <group ref={meshRef}>
        <mesh position={[0, 0.08, 0]} rotation={[0, 0, Math.PI / 2]} castShadow>
          <cylinderGeometry args={[0.12, 0.12, 0.82, 16]} />
          <meshStandardMaterial color="#334155" metalness={0.7} roughness={0.28} />
        </mesh>
        <mesh position={[0, 0.3, 0]} castShadow>
          <boxGeometry args={[0.32, 0.34, 0.24]} />
          <meshStandardMaterial color="#0f172a" emissive={activeColor} emissiveIntensity={0.2} metalness={0.35} roughness={0.35} />
        </mesh>
        <mesh position={[0, 0.3, 0.128]}>
          <circleGeometry args={[0.085, 24]} />
          <meshBasicMaterial color={activeColor} />
        </mesh>
      </group>
    );
  }

  if (isPressure) {
    return (
      <group ref={meshRef}>
        <mesh position={[0, 0.28, 0]} rotation={[Math.PI / 2, 0, 0]} castShadow>
          <cylinderGeometry args={[0.24, 0.24, 0.12, 24]} />
          <meshStandardMaterial color="#1e293b" metalness={0.65} roughness={0.28} />
        </mesh>
        <mesh position={[0, 0.28, 0.07]}>
          <circleGeometry args={[0.18, 32]} />
          <meshBasicMaterial color="#e2e8f0" />
        </mesh>
        <mesh position={[0.035, 0.3, 0.078]} rotation={[0, 0, -0.55]}>
          <boxGeometry args={[0.018, 0.13, 0.012]} />
          <meshBasicMaterial color="#dc2626" />
        </mesh>
        <mesh position={[0, -0.05, 0]}>
          <cylinderGeometry args={[0.06, 0.06, 0.42, 12]} />
          <meshStandardMaterial color={metalColor} metalness={0.7} roughness={0.3} />
        </mesh>
      </group>
    );
  }

  if (isLight) {
    return (
      <group ref={meshRef}>
        <mesh position={[0, 0.28, 0]} castShadow>
          <boxGeometry args={[0.42, 0.18, 0.36]} />
          <meshStandardMaterial color="#1e293b" metalness={0.45} roughness={0.38} />
        </mesh>
        <mesh position={[0, 0.39, 0]}>
          <boxGeometry args={[0.28, 0.06, 0.24]} />
          <meshBasicMaterial color={activeColor} />
        </mesh>
        <mesh position={[0, 0.03, 0]}>
          <cylinderGeometry args={[0.06, 0.09, 0.35, 12]} />
          <meshStandardMaterial color={metalColor} metalness={0.65} roughness={0.3} />
        </mesh>
      </group>
    );
  }

  if (isMotion) {
    return (
      <group ref={meshRef}>
        <mesh position={[0, 0.32, 0]} castShadow>
          <boxGeometry args={[0.42, 0.32, 0.28]} />
          <meshStandardMaterial color="#f1f5f9" roughness={0.34} />
        </mesh>
        <mesh position={[0, 0.31, 0.15]}>
          <sphereGeometry args={[0.12, 20, 16]} />
          <meshPhysicalMaterial color={activeColor} roughness={0.2} transmission={0.22} />
        </mesh>
        <mesh position={[0, -0.02, 0]}>
          <boxGeometry args={[0.18, 0.3, 0.12]} />
          <meshStandardMaterial color="#475569" roughness={0.45} />
        </mesh>
      </group>
    );
  }

  if (isCamera || isEnergy) {
    return (
      <group ref={meshRef}>
        <mesh position={[0, 0.26, 0]} castShadow>
          <boxGeometry args={[0.45, 0.42, 0.3]} />
          <meshStandardMaterial color={isCamera ? '#475569' : '#334155'} emissive={activeColor} emissiveIntensity={0.16} metalness={0.38} roughness={0.36} />
        </mesh>
        <mesh position={[0, 0.27, 0.16]}>
          <cylinderGeometry args={[0.1, 0.1, 0.06, 20]} />
          <meshStandardMaterial color={isCamera ? '#111827' : '#0f172a'} metalness={0.5} roughness={0.2} />
        </mesh>
        <mesh position={[0, 0.27, 0.2]}>
          <circleGeometry args={[0.055, 20]} />
          <meshBasicMaterial color={isCamera ? '#f472b6' : '#fbbf24'} />
        </mesh>
        <mesh position={[0, -0.05, 0]}>
          <cylinderGeometry args={[0.045, 0.07, 0.22, 12]} />
          <meshStandardMaterial color={metalColor} metalness={0.7} roughness={0.3} />
        </mesh>
      </group>
    );
  }

  return (
    <group ref={meshRef}>
      <mesh position={[0, 0.24, 0]} castShadow>
        <boxGeometry args={[0.34, 0.42, 0.28]} />
        <meshStandardMaterial color="#334155" emissive={activeColor} emissiveIntensity={0.14} metalness={0.45} roughness={0.38} />
      </mesh>
      {[-0.11, 0, 0.11].map((x) => (
        <mesh key={x} position={[x, 0.24, 0.145]}>
          <boxGeometry args={[0.045, 0.23, 0.018]} />
          <meshStandardMaterial color={metalColor} metalness={0.6} roughness={0.3} />
        </mesh>
      ))}
      <mesh position={[0, -0.13, 0]}>
        <cylinderGeometry args={[0.045, 0.07, 0.34, 12]} />
        <meshStandardMaterial color="#64748b" metalness={0.65} roughness={0.32} />
      </mesh>
      <mesh position={[0, 0.52, 0]}>
        <sphereGeometry args={[0.065, 16, 12]} />
        <meshBasicMaterial color={activeColor} />
      </mesh>
    </group>
  );
}

function DomainResourceNode({ resource, name, selected, showLabels, onClick }) {
  const accent = resource.domain === 'water' ? '#38bdf8' : '#f59e0b';
  const cylinder = (radius, height, color, y) => (
    <mesh position={[0, y, 0]} castShadow receiveShadow>
      <cylinderGeometry args={[radius, radius, height, 16]} />
      <meshStandardMaterial color={color} metalness={0.25} roughness={0.55} />
    </mesh>
  );
  const box = (size, color, position) => (
    <mesh position={position} castShadow receiveShadow>
      <boxGeometry args={size} />
      <meshStandardMaterial color={color} metalness={0.18} roughness={0.65} />
    </mesh>
  );

  return (
    <group onClick={onClick}>
      {resource.shape === 'water_tank' && <>
        {cylinder(0.7, 1.8, '#256d85', 0.95)}
        {cylinder(0.73, 0.12, '#7dd3fc', 1.9)}
        {cylinder(0.16, 0.2, '#cbd5e1', 2.06)}
      </>}
      {resource.shape === 'purification_unit' && <>
        {box([1.25, 1.4, 0.85], '#64748b', [0, 0.75, 0])}
        {cylinder(0.28, 1.45, '#38bdf8', 0.8)}
        {box([0.18, 0.2, 0.04], '#a7f3d0', [0, 1.18, 0.44])}
      </>}
      {resource.shape === 'irrigation_system' && <>
        {box([1.5, 0.12, 0.12], '#0e7490', [0, 0.42, 0])}
        {box([0.12, 0.8, 0.12], '#38bdf8', [-0.62, 0.8, 0])}
        {box([0.12, 0.8, 0.12], '#38bdf8', [0.62, 0.8, 0])}
        {cylinder(0.12, 0.18, '#e2e8f0', 1.25)}
      </>}
      {resource.shape === 'water_loop' && <>
        {box([1.2, 0.13, 0.13], '#0e7490', [0, 0.55, 0])}
        {box([0.13, 0.75, 0.13], '#38bdf8', [-0.52, 0.9, 0])}
        {box([0.13, 0.75, 0.13], '#38bdf8', [0.52, 0.9, 0])}
        {cylinder(0.23, 0.5, '#14b8a6', 0.92)}
      </>}
      {resource.shape === 'waste_container' && <>
        {box([0.92, 1.2, 0.82], '#15803d', [0, 0.65, 0])}
        {box([1.02, 0.12, 0.9], '#166534', [0, 1.3, 0])}
      </>}
      {resource.shape === 'composting_batch' && <>
        <mesh position={[0, 0.48, 0]} scale={[1.15, 0.72, 0.9]} castShadow receiveShadow>
          <sphereGeometry args={[0.8, 18, 12]} />
          <meshStandardMaterial color="#854d0e" roughness={0.95} />
        </mesh>
        {box([1.4, 0.1, 0.12], '#a16207', [0, 0.52, 0])}
      </>}
      {resource.shape === 'recycling_batch' && <>
        {box([1.1, 0.95, 0.85], '#64748b', [0, 0.55, 0])}
        {box([0.75, 0.12, 0.04], '#22c55e', [0, 0.7, 0.44])}
      </>}
      {resource.shape === 'hazardous_storage' && <>
        {cylinder(0.52, 1.35, '#b91c1c', 0.72)}
        {cylinder(0.55, 0.12, '#7f1d1d', 1.45)}
        {box([0.45, 0.22, 0.035], '#fef2f2', [0, 0.78, 0.51])}
      </>}
      {selected && <mesh position={[0, 0.05, 0]}>
        <cylinderGeometry args={[0.95, 0.95, 0.035, 28]} />
        <meshBasicMaterial color={accent} transparent opacity={0.75} />
      </mesh>}
      {showLabels && <Billboard position={[0, 2.25, 0]}>
        <Text fontSize={0.22} color="#e2e8f0" anchorX="center" anchorY="bottom" outlineWidth={0.02} outlineColor="#0f172a">{name}</Text>
      </Billboard>}
    </group>
  );
}

function SensorNode({ position, rotation = [0, 0, 0], type, value, unit, readingStatus, name, selected, onClick, showLabels, showTelemetry, sceneModel = 'procedural' }) {
  const meshRef = useRef();
  const ringRef = useRef();
  const sensorTime = useRef(0);
  const safePosition = normalizeEntityPosition(position);
  const normalizedType = String(type || 'sensor').trim().toLowerCase().replace(/[\s-]+/g, '_');
  const effectiveSceneModel = getEffectiveSceneModel('sensor', normalizedType, sceneModel);

  useFrame((state, delta) => {
    if (!meshRef.current) return;
    sensorTime.current += delta;
    const pulse = 1 + Math.sin(sensorTime.current * 2.8) * 0.12;
    const scale = (selected ? 1.12 : 0.88) * pulse;
    meshRef.current.scale.set(scale, scale, scale);
    if (ringRef.current) {
      ringRef.current.rotation.z += delta * 0.7;
      ringRef.current.material.opacity = selected ? 0.7 : 0.35;
    }
  });

  const sensorColors = {
    temperature: '#FF6B6B',
    humidity: '#4ECDC4',
    pressure: '#45B7D1',
    light: '#FFD93D',
    motion: '#FF6B9D',
    flow: '#38bdf8',
    water_quality: '#22d3ee',
    ph: '#a78bfa',
    soil_moisture: '#84cc16',
    energy: '#fbbf24',
    camera: '#c4b5fd',
  };

  const color = sensorColors[normalizedType] || '#22d3ee';
  const attention = readingStatus === 'warning' || readingStatus === 'critical';

  return (
    <group position={safePosition} rotation={rotation} onClick={onClick} onPointerDown={onClick}>
      {selected && (
        <mesh ref={ringRef} scale={[1.5, 1.5, 1.5]} rotation={[Math.PI / 2, 0, 0]}>
          <torusGeometry args={[0.32, 0.045, 16, 100]} />
          <meshBasicMaterial color="#7dd3fc" transparent opacity={0.5} />
        </mesh>
      )}
      <ConfiguredSceneModel
        modelKey={effectiveSceneModel}
        fallback={(
          <SensorProceduralModel
            type={normalizedType}
            color={color}
            selected={selected}
            meshRef={meshRef}
          />
        )}
      />
      {effectiveSceneModel !== 'procedural' && (
        <mesh ref={meshRef} position={[0, 0.12, 0]}>
          <sphereGeometry args={[0.045, 12, 12]} />
          <meshBasicMaterial color={attention ? '#f87171' : color} transparent opacity={0.95} />
        </mesh>
      )}
      {showLabels && selected && <Billboard position={[0, 0.95, 0]}><Text fontSize={0.3} color="#e2e8f0" anchorX="center" anchorY="bottom" outlineWidth={0.025} outlineColor="#020617">{name || type}</Text></Billboard>}
      {showTelemetry && value !== undefined && value !== null && (
        <Billboard position={[0, attention ? 1.58 : 1.28, 0]}>
          <Text fontSize={0.24} color="#bfdbfe" anchorX="center" anchorY="bottom" outlineWidth={0.025} outlineColor="#020617">
            {`${name || type}: ${value}${unit ? ` ${unit}` : ''}`}
          </Text>
        </Billboard>
      )}
    </group>
  );
}

function AssetConditionLabel({ status, lastUpdated, selected }) {
  const normalized = String(status || '').toLowerCase();
  const parsedTimestamp = lastUpdated ? new Date(lastUpdated).getTime() : NaN;
  const hasTimestamp = Number.isFinite(parsedTimestamp);
  const stale = hasTimestamp && Date.now() - parsedTimestamp >= 5 * 60 * 1000;
  const alertLabel = ['critical', 'warning', 'offline', 'error'].includes(normalized)
    ? normalized === 'error' ? 'OFFLINE' : normalized.toUpperCase()
    : null;
  const freshnessLabel = !hasTimestamp ? 'FRESHNESS UNKNOWN' : stale ? 'STALE' : null;
  const label = alertLabel || (stale ? 'STALE' : selected ? freshnessLabel || (normalized === 'unknown' ? 'UNKNOWN' : null) : null);
  if (!label) return null;
  return (
    <Billboard position={[0, 1.65, 0]}>
      <Text fontSize={0.18} color={normalized === 'critical' || normalized === 'error' ? '#fecaca' : stale || normalized === 'warning' ? '#fde68a' : '#ddd6fe'} anchorX="center" anchorY="bottom" outlineWidth={0.02} outlineColor="#020617">
        {label}
      </Text>
    </Billboard>
  );
}

function AssetSourceLabel({ asset }) {
  const adapter = String(asset.adapter_type || '').toLowerCase();
  const isSimulation = adapter === 'simulation';
  const label = isSimulation
    ? `SIMULATION · ${asset.simulation_enabled ? 'ON' : 'PAUSED'}`
    : adapter && adapter !== 'unknown'
      ? `${adapter.toUpperCase()} ADAPTER · ${asset.commissioned ? 'COMMISSIONED' : 'NOT COMMISSIONED'}`
      : 'SOURCE UNKNOWN';
  const color = isSimulation ? '#c4b5fd' : adapter && adapter !== 'unknown' ? '#bae6fd' : '#fcd34d';
  return (
    <Billboard position={[0, 2.05, 0]}>
      <Text fontSize={0.17} color={color} anchorX="center" anchorY="bottom" outlineWidth={0.03} outlineColor="#020617" depthOffset={-2}>
        {label}
      </Text>
    </Billboard>
  );
}

function HistoricalTrail({ samples = [] }) {
  const points = samples
    .filter((sample) => Array.isArray(sample.position) && sample.position.length === 3)
    .slice()
    .sort((left, right) => left.time.getTime() - right.time.getTime())
    .map((sample) => normalizeEntityPosition(sample.position));
  if (points.length < 2) return null;
  return <Line points={points} color="#facc15" lineWidth={2} transparent opacity={0.85} />;
}

function SensorCoverageOverlay({ sensor }) {
  const radius = sensorCoverageRadius(sensor);
  if (!radius) return null;
  const sensorHeight = normalizeEntityPosition(sensor.position)[1];
  return (
    <group position={[0, -sensorHeight + 0.025, 0]}>
      <mesh rotation={[-Math.PI / 2, 0, 0]}>
        <circleGeometry args={[radius, 64]} />
        <meshBasicMaterial color="#38bdf8" transparent opacity={0.055} depthWrite={false} side={THREE.DoubleSide} />
      </mesh>
      <mesh rotation={[-Math.PI / 2, 0, 0]}>
        <ringGeometry args={[radius * 0.985, radius, 64]} />
        <meshBasicMaterial color="#38bdf8" transparent opacity={0.7} side={THREE.DoubleSide} />
      </mesh>
      <Billboard position={[0, 0.08, radius]}>
        <Text fontSize={0.16} color="#bae6fd" anchorX="center" anchorY="bottom" outlineWidth={0.02} outlineColor="#020617">
          {`Configured coverage · ${radius} m`}
        </Text>
      </Billboard>
    </group>
  );
}

function RobotRouteOverlay({ robot }) {
  const points = normalizeRoutePoints(robot);
  if (points.length < 2) return null;
  const task = robot.state?.active_task_name || robot.state?.active_task_id;
  const source = robot.reported_route.source;
  return (
    <group>
      <Line points={points} color="#a78bfa" lineWidth={2} dashed />
      <Billboard position={points[0]}>
        <Text fontSize={0.16} color="#ddd6fe" anchorX="center" anchorY="bottom" outlineWidth={0.02} outlineColor="#020617">
          {`Reported route · ${source}${task ? ` · ${task}` : ''}`}
        </Text>
      </Billboard>
    </group>
  );
}

function EstateSiteBoundary({ siteLayout }) {
  const footprint = getSiteFootprint(siteLayout);
  if (!footprint) return null;
  const { width, depth } = footprint;

  const corners = [
    [footprint.minX, 0.06, footprint.minZ],
    [footprint.maxX, 0.06, footprint.minZ],
    [footprint.maxX, 0.06, footprint.maxZ],
    [footprint.minX, 0.06, footprint.maxZ],
    [footprint.minX, 0.06, footprint.minZ],
  ];

  return (
    <group>
      <Line points={corners} color="#d9f99d" lineWidth={1.5} transparent opacity={0.8} />
      <Billboard position={[(footprint.minX + footprint.maxX) / 2, 0.2, footprint.minZ]}>
        <Text
          fontSize={Math.min(Math.max(Math.min(width, depth) * 0.018, 0.65), 1.1)}
          color="#ecfccb"
          anchorX="center"
          anchorY="bottom"
          outlineWidth={0.06}
          outlineColor="#172117"
        >
          {`SITE FOOTPRINT · ${width} × ${depth} m · PLANNING CONTEXT`}
        </Text>
      </Billboard>
    </group>
  );
}

// Connection Lines Component
function ConnectionLines({ robots, sensors }) {
  const getBeamTransform = (from, to) => {
    const safeFrom = normalizeEntityPosition(from);
    const safeTo = normalizeEntityPosition(to);
    const start = new THREE.Vector3(...safeFrom);
    const end = new THREE.Vector3(...safeTo);
    const direction = new THREE.Vector3().subVectors(end, start);
    const length = direction.length();
    const midpoint = new THREE.Vector3().addVectors(start, end).multiplyScalar(0.5);
    const orientation = new THREE.Quaternion().setFromUnitVectors(
      new THREE.Vector3(0, 1, 0),
      direction.clone().normalize()
    );
    return { midpoint, orientation, length };
  };

  return (
    <group>
      {robots.map((robot, i) => (
        sensors.map((sensor, j) => {
          const robotPosition = normalizeEntityPosition(robot.position);
          const sensorPosition = normalizeEntityPosition(sensor.position);
          const distance = Math.hypot(
            robotPosition[0] - sensorPosition[0],
            robotPosition[2] - sensorPosition[2]
          );

          if (distance < 10) {
            const { midpoint, orientation, length } = getBeamTransform(robotPosition, sensorPosition);
            return (
              <mesh key={`${i}-${j}`} position={midpoint} quaternion={orientation}>
                <cylinderGeometry args={[0.03, 0.03, Math.max(length, 0.1), 8]} />
                <meshStandardMaterial color="#35f2ff" transparent opacity={0.18} emissive="#35f2ff" emissiveIntensity={0.3} />
              </mesh>
            );
          }
          return null;
        }))
      )}
    </group>
  );
}

function CoverageZone({ zone, selected, onClick }) {
  const safePosition = normalizeEntityPosition(zone.position);
  const safeSize = normalizeEntitySize(zone.size || [10, 2, 10]);
  const color = zone.color || '#38bdf8';

  return (
    <group position={safePosition}>
      <mesh position={[0, 0.19, 0]} onClick={onClick} receiveShadow>
        <boxGeometry args={[safeSize[0] * 0.96, 0.04, safeSize[2] * 0.96]} />
        <meshStandardMaterial color={color} transparent opacity={selected ? 0.09 : 0.025} roughness={1} depthWrite={false} />
      </mesh>
    </group>
  );
}

function DeviceStatusRing({ position, status, color, selected }) {
  const ringRef = useRef();
  const safePosition = normalizeEntityPosition(position);

  useFrame((state) => {
    if (!ringRef.current) return;
    ringRef.current.rotation.z += 0.015;
    ringRef.current.material.opacity = selected ? 0.9 : 0.54;
  });

  const statusMap = {
    active: '#34d399',
    charging: '#fbbf24',
    idle: '#60a5fa',
    warning: '#f87171',
    critical: '#ef4444',
    normal: '#34d399',
    online: '#34d399',
    offline: '#64748b',
    error: '#ef4444',
    secure: '#a78bfa',
    unknown: '#a78bfa',
    default: '#a5f3fc',
  };

  const ringColor = statusMap[String(status || '').toLowerCase()] || statusMap.unknown;

  return (
    <group position={safePosition}>
      <mesh ref={ringRef} rotation={[Math.PI / 2, 0, 0]}>
        <torusGeometry args={[0.8, 0.08, 16, 80]} />
        <meshBasicMaterial color={ringColor} transparent opacity={0.7} />
      </mesh>
      <mesh position={[0, 0.18, 0]}>
        <sphereGeometry args={[0.12, 20, 20]} />
        <meshBasicMaterial color={ringColor} transparent opacity={0.9} />
      </mesh>
    </group>
  );
}

function ActuatorProceduralModel({ deviceType, active }) {
  const type = String(deviceType || '').trim().toLowerCase().replace(/[\s-]+/g, '_');
  const isPump = type.includes('pump');
  const isValve = type.includes('valve');
  const isGate = type.includes('gate') || type.includes('door') || type.includes('barrier');
  const isLighting = type.includes('light') || type.includes('lamp');
  const shellColor = active ? '#f59e0b' : '#475569';
  const metalColor = active ? '#fbbf24' : '#94a3b8';

  if (isPump || isValve) {
    return (
      <group>
        <mesh position={[0, 0.18, 0]} castShadow>
          <boxGeometry args={[0.72, 0.25, 0.52]} />
          <meshStandardMaterial color="#1e293b" metalness={0.7} roughness={0.32} />
        </mesh>
        <mesh position={[0, 0.48, 0]} rotation={[0, 0, Math.PI / 2]} castShadow>
          <cylinderGeometry args={[0.2, 0.2, 0.74, 20]} />
          <meshStandardMaterial color={shellColor} emissive={metalColor} emissiveIntensity={active ? 0.2 : 0.04} metalness={0.6} roughness={0.3} />
        </mesh>
        <mesh position={[0, 0.48, 0.4]} rotation={[Math.PI / 2, 0, 0]}>
          <cylinderGeometry args={[0.15, 0.15, 0.14, 16]} />
          <meshStandardMaterial color={metalColor} metalness={0.75} roughness={0.25} />
        </mesh>
        {isValve && (
          <group position={[0, 0.92, 0]}>
            <mesh>
              <cylinderGeometry args={[0.045, 0.045, 0.45, 12]} />
              <meshStandardMaterial color={metalColor} metalness={0.75} roughness={0.25} />
            </mesh>
            <mesh rotation={[Math.PI / 2, 0, 0]}>
              <torusGeometry args={[0.22, 0.035, 8, 24]} />
              <meshStandardMaterial color="#ef4444" metalness={0.35} roughness={0.35} />
            </mesh>
          </group>
        )}
      </group>
    );
  }

  if (isGate) {
    return (
      <group>
        <mesh position={[0, 0.5, 0]} castShadow>
          <boxGeometry args={[0.42, 0.78, 0.36]} />
          <meshStandardMaterial color={shellColor} metalness={0.55} roughness={0.35} />
        </mesh>
        <mesh position={[0.48, 0.82, 0]} rotation={[0, 0, Math.PI / 2]}>
          <cylinderGeometry args={[0.055, 0.055, 0.96, 12]} />
          <meshStandardMaterial color={metalColor} metalness={0.65} roughness={0.3} />
        </mesh>
        <mesh position={[0, 0.5, 0.2]}>
          <boxGeometry args={[0.13, 0.2, 0.06]} />
          <meshBasicMaterial color={active ? '#34d399' : '#f87171'} />
        </mesh>
      </group>
    );
  }

  if (isLighting) {
    return (
      <group>
        <mesh position={[0, 0.78, 0]} castShadow>
          <cylinderGeometry args={[0.065, 0.09, 1.45, 12]} />
          <meshStandardMaterial color="#475569" metalness={0.68} roughness={0.28} />
        </mesh>
        <mesh position={[0, 1.52, 0.22]} rotation={[0.35, 0, 0]} castShadow>
          <boxGeometry args={[0.56, 0.16, 0.42]} />
          <meshStandardMaterial color="#334155" metalness={0.45} roughness={0.3} />
        </mesh>
        <mesh position={[0, 1.42, 0.22]}>
          <boxGeometry args={[0.4, 0.04, 0.28]} />
          <meshBasicMaterial color={active ? '#fde68a' : '#64748b'} />
        </mesh>
      </group>
    );
  }

  return (
    <group>
      <mesh position={[0, 0.48, 0]} castShadow>
        <boxGeometry args={[0.72, 0.9, 0.56]} />
        <meshStandardMaterial color={shellColor} emissive={metalColor} emissiveIntensity={active ? 0.15 : 0.025} metalness={0.46} roughness={0.38} />
      </mesh>
      {[-0.22, -0.11, 0, 0.11, 0.22].map((x) => (
        <mesh key={x} position={[x, 0.5, 0.29]}>
          <boxGeometry args={[0.045, 0.52, 0.025]} />
          <meshStandardMaterial color="#0f172a" metalness={0.35} roughness={0.45} />
        </mesh>
      ))}
      <mesh position={[0, 0.52, 0.32]}>
        <boxGeometry args={[0.15, 0.06, 0.025]} />
        <meshBasicMaterial color={active ? '#34d399' : '#64748b'} />
      </mesh>
      <mesh position={[0.28, 0.46, 0.3]}>
        <boxGeometry args={[0.025, 0.14, 0.04]} />
        <meshStandardMaterial color="#cbd5e1" metalness={0.7} roughness={0.25} />
      </mesh>
    </group>
  );
}

function ActuatorNode({ position, rotation = [0, 0, 0], status, output, name, deviceType, selected, showLabels, onClick, sceneModel = 'procedural' }) {
  const safePosition = normalizeEntityPosition(position);
  const active = output === 'active' || status === 'active';
  const effectiveSceneModel = getEffectiveSceneModel('actuator', deviceType, sceneModel);

  return (
    <group position={safePosition} rotation={rotation} onClick={onClick} onPointerDown={onClick}>
      <ConfiguredSceneModel
        modelKey={effectiveSceneModel}
        fallback={<ActuatorProceduralModel deviceType={deviceType} active={active} />}
      />
      {selected && <mesh rotation={[Math.PI / 2, 0, 0]}>
        <torusGeometry args={[0.7, 0.07, 16, 64]} />
        <meshBasicMaterial color="#fef08a" transparent opacity={0.85} />
      </mesh>}
      {showLabels && selected && <Billboard position={[0, 1.15, 0]}><Text fontSize={0.3} color="#e2e8f0" anchorX="center" anchorY="bottom" outlineWidth={0.025} outlineColor="#020617">{name || 'Actuator'}</Text></Billboard>}
    </group>
  );
}

function SceneDynamics({ lightIntensity = 1, estateSpan = 100 }) {
  const sunPosition = [-estateSpan * 0.75, estateSpan * 1.6, estateSpan * 0.5];
  return (
    <>
      <directionalLight
        position={sunPosition}
        intensity={1.35 * lightIntensity}
        castShadow
        shadow-mapSize-width={1024}
        shadow-mapSize-height={1024}
        shadow-bias={-0.00015}
        shadow-normalBias={0.04}
        shadow-camera-near={1}
        shadow-camera-far={estateSpan * 4}
        shadow-camera-left={-estateSpan * 0.8}
        shadow-camera-right={estateSpan * 0.8}
        shadow-camera-top={estateSpan * 0.8}
        shadow-camera-bottom={-estateSpan * 0.8}
      />
      <GizmoHelper alignment="bottom-left" margin={[72, 72]}>
        <GizmoViewport axisColors={['#ef4444', '#22c55e', '#3b82f6']} labelColor="#f8fafc" />
      </GizmoHelper>
      <directionalLight position={[estateSpan * 0.5, estateSpan * 0.3, -estateSpan * 0.5]} intensity={0.18 * lightIntensity} color="#c9d9e8" />
    </>
  );
}

function SceneCameraController({ preset, target, radius, bounds, focusTarget, focusRadius, zoomLevel, controlsRef, revision, cameraOrbit }) {
  const { camera, size } = useThree();
  const activeTarget = focusTarget || target;
  const targetX = activeTarget[0];
  const targetY = activeTarget[1];
  const targetZ = activeTarget[2];
  const activeRadius = focusTarget ? focusRadius : radius;
  const orbitAzimuth = Number.isFinite(cameraOrbit?.azimuth) ? cameraOrbit.azimuth : 0;
  const orbitElevation = Number.isFinite(cameraOrbit?.elevation) ? cameraOrbit.elevation : 0;
  const { minX, maxX, minY, maxY, minZ, maxZ } = bounds;

  useEffect(() => {
    const aspect = Math.max(size.width / Math.max(size.height, 1), 0.1);
    const verticalFov = THREE.MathUtils.degToRad(camera.fov);
    const horizontalFov = 2 * Math.atan(Math.tan(verticalFov / 2) * aspect);
    const limitingFov = Math.min(verticalFov, horizontalFov);
    const positions = {
      home: [1, 0.78, 1],
      top: [0, 1, 0.001],
      bottom: [0, -1, 0.001],
      front: [0, 0.3, 1],
      back: [0, 0.3, -1],
      side: [1, 0.3, 0],
      left: [-1, 0.3, 0],
      isometric: [1, 0.62, 1],
      geographic: [0.35, 1, 0.94],
      'estate-overview': [0.72, 0.68, 0.72],
      'building-exterior': [0.15, 0.38, 1],
      'asset-inspector': [0.35, 0.55, 0.76],
    };
    const baseDirection = new Vector3(...(positions[preset] || positions.home)).normalize();
    const baseAzimuth = Math.atan2(baseDirection.x, baseDirection.z);
    const baseElevation = Math.asin(THREE.MathUtils.clamp(baseDirection.y, -1, 1));
    const elevation = THREE.MathUtils.clamp(
      baseElevation + orbitElevation,
      -Math.PI / 2 + 0.01,
      Math.PI / 2 - 0.01,
    );
    const azimuth = baseAzimuth + orbitAzimuth;
    const direction = new Vector3(
      Math.cos(elevation) * Math.sin(azimuth),
      Math.sin(elevation),
      Math.cos(elevation) * Math.cos(azimuth),
    );
    const distance = focusTarget
      ? Math.max(activeRadius, 1) / Math.sin(limitingFov / 2) * 1.05 * zoomLevel
      : getCameraFitDistance({
        bounds: { minX, maxX, minY, maxY, minZ, maxZ },
        target: [targetX, targetY, targetZ],
        direction: direction.toArray(),
        aspect,
        verticalFov: camera.fov,
      }) * zoomLevel;
    camera.position.set(targetX, targetY, targetZ).addScaledVector(direction, distance);
    camera.near = Math.max(0.01, distance / 1000);
    camera.far = Math.max(1000, distance * 12);
    camera.updateProjectionMatrix();
    camera.lookAt(targetX, targetY, targetZ);
    if (controlsRef.current) {
      controlsRef.current.target.set(targetX, targetY, targetZ);
      controlsRef.current.minDistance = Math.max(0.5, activeRadius * 0.025);
      controlsRef.current.maxDistance = Math.max(distance * 8, activeRadius * 8);
      controlsRef.current.update();
    }
  }, [activeRadius, camera, maxX, maxY, maxZ, minX, minY, minZ, controlsRef, focusTarget, preset, size.height, size.width, targetX, targetY, targetZ, zoomLevel, revision, orbitAzimuth, orbitElevation]);

  return null;
}

// Main Estate Scene Component
export const EstateScene = ({ 
  robots = [], 
  sensors = [], 
  actuators = [],
  zones = [], 
  selectedEntity = null, 
  onEntitySelect = () => {},
  summaryMode = 'operational',
  viewMode = 'realworld',
  siteLayout = null,
  cameraPreset = 'home',
  cameraOrbit = { azimuth: 0, elevation: 0 },
  interactionMode = 'orbit',
  transformMode = 'select',
  gridSnap = 1,
  canTransform = false,
  onTransformCommit = () => {},
  pendingTransforms = {},
  placementMode = false,
  placementKind = 'sensor',
  placementPosition = null,
  placementSize = [10, 4, 10],
  onViewportPlace = () => {},
  zoomLevel = 1,
  layers = {},
  labelDensity = 'selected',
  lightIntensity = 1,
  autoRotate = false,
  cameraRevision = 0,
  focusTarget = null,
  focusRadius = 4,
  historicalTrail = [],
  onPerformanceSample = () => {},
}) => {
  const [isClient, setIsClient] = useState(false);
  const controlsRef = useRef(null);
  const performanceFrameRef = useRef({ frames: 0, startedAt: 0 });
  const interactionStartedAtRef = useRef(null);
  const performanceSampleRef = useRef({
    load_time_ms: null,
    frame_rate_fps: null,
    memory_mb: null,
    interaction_latency_ms: null,
  });

  useEffect(() => {
    setIsClient(true);
  }, []);

  useEffect(() => {
    if (!isClient || typeof window === 'undefined') return undefined;
    if (typeof window.requestAnimationFrame !== 'function') return undefined;

    const startedAt = window.performance?.now ? window.performance.now() : Date.now();
    const navigationStart = window.performance?.timeOrigin || 0;
    const loadTimeMs = navigationStart ? Math.max(0, startedAt - navigationStart) : null;
    let animationFrame = null;
    let completed = false;
    const sampleFrame = () => {
      if (completed) return;
      const elapsed = (window.performance?.now ? window.performance.now() : Date.now()) - startedAt;
      performanceFrameRef.current.frames += 1;
      if (elapsed >= 3000) {
        completed = true;
        const memoryInfo = window.performance?.memory;
        const sample = {
          load_time_ms: loadTimeMs === null ? null : Math.round(loadTimeMs),
          frame_rate_fps: Math.round((performanceFrameRef.current.frames * 1000) / elapsed),
          memory_mb: memoryInfo?.usedJSHeapSize
            ? Math.round((memoryInfo.usedJSHeapSize / 1048576) * 10) / 10
            : null,
          interaction_latency_ms: performanceSampleRef.current.interaction_latency_ms,
          low_performance: ((performanceFrameRef.current.frames * 1000) / elapsed) < 30,
          viewport_profile: {
            width: window.innerWidth,
            height: window.innerHeight,
            touch: window.matchMedia?.('(pointer: coarse)').matches === true,
          },
          measured_at: new Date().toISOString(),
          viewport: {
            width: window.innerWidth,
            height: window.innerHeight,
          },
        };
        performanceSampleRef.current = sample;
        onPerformanceSample(sample);
        return;
      }
      animationFrame = window.requestAnimationFrame(sampleFrame);
    };
    performanceFrameRef.current = { frames: 0, startedAt };
    animationFrame = window.requestAnimationFrame(sampleFrame);

    return () => {
      completed = true;
      if (animationFrame !== null) window.cancelAnimationFrame?.(animationFrame);
    };
  }, [isClient, onPerformanceSample]);

  if (!isClient) {
    return (
      <div className="h-full w-full bg-black/50 border border-aegis-primary/20 rounded-lg flex items-center justify-center">
        <div className="text-aegis-muted">Loading 3D Estate...</div>
      </div>
    );
  }

  const applyTransformDraft = (entity, fallbackType) => {
    const type = entity.type || fallbackType;
    const draft = pendingTransforms[`${type}:${entity.id}`];
    if (!draft) return { ...entity, type };
    const orientation = draft.orientation || entity.orientation;
    return {
      ...entity,
      type,
      position: draft.position || entity.position,
      orientation,
      rotation: orientation
        ? ['x', 'y', 'z'].map((axis) => (finiteNumber(orientation[axis], 0) * Math.PI) / 180)
        : entity.rotation,
      ...(draft.dimensions ? {
        dimensions: draft.dimensions,
        size: [draft.dimensions.width, draft.dimensions.height, draft.dimensions.depth],
      } : {}),
    };
  };
  const handleEntityClick = (event, entity) => {
    dispatchSceneEntitySelection({
      event,
      entity,
      onSelect: onEntitySelect,
      placementMode,
    });
  };
  const displayZones = normalizeDisplayEntities(zones.map((zone) => applyTransformDraft(zone, 'zone')), 'zone');
  const displayRobots = normalizeDisplayEntities(robots.map((robot) => applyTransformDraft(robot, 'robot')), 'robot');
  const displaySensors = normalizeDisplayEntities(sensors.map((sensor) => applyTransformDraft(sensor, 'sensor')), 'sensor');
  const displayActuators = normalizeDisplayEntities(actuators.map((actuator) => applyTransformDraft(actuator, 'actuator')), 'actuator');
  const attentionCount = displaySensors.filter((sensor) => ['warning', 'critical'].includes(String(sensor.state?.reading_status || '').toLowerCase())).length;
  const inferredCount = displayZones.filter((zone) => zone.spatial_status !== 'surveyed').length;
  const hasData = displayZones.length + displayRobots.length + displaySensors.length + displayActuators.length > 0;
  const worldAssets = [...displayRobots, ...displaySensors, ...displayActuators];
  const hasSceneObjects = displayZones.length + worldAssets.length > 0;
  const bounds = {
    minX: hasSceneObjects ? Infinity : -40,
    maxX: hasSceneObjects ? -Infinity : 40,
    minY: 0,
    maxY: hasSceneObjects ? 0 : 6,
    minZ: hasSceneObjects ? Infinity : -40,
    maxZ: hasSceneObjects ? -Infinity : 40,
  };
  const siteFootprint = getSiteFootprint(siteLayout);
  if (siteFootprint) {
    bounds.minX = Math.min(bounds.minX, siteFootprint.minX);
    bounds.maxX = Math.max(bounds.maxX, siteFootprint.maxX);
    bounds.minZ = Math.min(bounds.minZ, siteFootprint.minZ);
    bounds.maxZ = Math.max(bounds.maxZ, siteFootprint.maxZ);
  }
  displayZones.forEach((zone) => {
    const position = normalizeEntityPosition(zone.position);
    const size = normalizeBuildingSize(zone.size);
    bounds.minX = Math.min(bounds.minX, position[0] - size[0] / 2);
    bounds.maxX = Math.max(bounds.maxX, position[0] + size[0] / 2);
    bounds.minY = Math.min(bounds.minY, position[1]);
    bounds.maxY = Math.max(bounds.maxY, position[1] + Math.min(Math.max(size[1], 3), 6) + 1.6);
    bounds.minZ = Math.min(bounds.minZ, position[2] - size[2] / 2);
    bounds.maxZ = Math.max(bounds.maxZ, position[2] + size[2] / 2);
  });
  worldAssets.forEach((asset) => {
    const position = normalizeEntityPosition(asset.position);
    bounds.minX = Math.min(bounds.minX, position[0] - 1.5);
    bounds.maxX = Math.max(bounds.maxX, position[0] + 1.5);
    bounds.minY = Math.min(bounds.minY, position[1]);
    bounds.maxY = Math.max(bounds.maxY, position[1] + 3);
    bounds.minZ = Math.min(bounds.minZ, position[2] - 1.5);
    bounds.maxZ = Math.max(bounds.maxZ, position[2] + 1.5);
  });
  const { minX, maxX, minY, maxY, minZ, maxZ } = bounds;
  const centerX = (minX + maxX) / 2;
  const centerY = (minY + maxY) / 2;
  const centerZ = (minZ + maxZ) / 2;
  const estateSpan = Math.max(maxX - minX, maxZ - minZ, 20);
  const sceneRadius = Math.max(Math.hypot((maxX - minX) / 2, (maxY - minY) / 2, (maxZ - minZ) / 2), 8);
  const cameraDistance = sceneRadius * 3 * zoomLevel;
  const cameraPosition = [centerX + cameraDistance, centerY + cameraDistance * 0.78, centerZ + cameraDistance];
  const groundSize = Math.max(estateSpan * 1.2, 160);
  const sceneLayers = {
    zones: layers.zones !== false,
    labels: layers.labels !== false,
    robots: layers.robots !== false,
    sensors: layers.sensors !== false,
    actuators: layers.actuators !== false,
    connections: layers.connections === true,
    grid: layers.grid !== false,
    alerts: layers.alerts !== false,
    telemetry: layers.telemetry === true,
    source: layers.source !== false,
    trails: layers.trails === true,
    coverage: layers.coverage === true,
    routes: layers.routes === true,
  };
  const sceneTarget = [centerX, centerY, centerZ];

  return (
    <div className="flex h-full w-full flex-col gap-4">
      <div
        className="aegis-canvas-shell relative min-h-120 flex-1 overflow-hidden rounded-3xl border border-slate-800 bg-slate-950/95 shadow-[0_0_30px_rgba(34,211,238,0.14)]"
        style={{
          boxShadow: 'inset 0 1px 0 rgba(255,255,255,0.08), 0 0 35px rgba(34,211,238,0.12)',
          touchAction: 'none',
          WebkitUserSelect: 'none',
          userSelect: 'none',
        }}
        onPointerDown={() => {
          interactionStartedAtRef.current = window.performance?.now ? window.performance.now() : Date.now();
        }}
        onPointerUp={() => {
          if (interactionStartedAtRef.current === null) return;
          const now = window.performance?.now ? window.performance.now() : Date.now();
          const latency = Math.round(now - interactionStartedAtRef.current);
          interactionStartedAtRef.current = null;
          const sample = {
            ...performanceSampleRef.current,
            interaction_latency_ms: latency,
            measured_at: new Date().toISOString(),
          };
          performanceSampleRef.current = sample;
          onPerformanceSample(sample);
        }}
      >
        <div className="pointer-events-none absolute left-4 top-4 z-10 rounded-full border border-cyan-500/30 bg-slate-950/65 px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.25em] text-cyan-200 shadow-[0_0_20px_rgba(34,211,238,0.1)] backdrop-blur-sm">
          {summaryMode === 'layout' ? 'SITE LAYOUT PREVIEW' : '3D DIGITAL TWIN'}
        </div>

        <div className="pointer-events-none absolute left-4 top-12 z-10 flex flex-wrap gap-2 font-mono text-[10px]">
          {summaryMode === 'layout' ? (
            <>
              <span className="rounded border border-emerald-500/30 bg-emerald-950/70 px-2 py-1 text-emerald-200">Customer blueprint</span>
              <span className="rounded border border-slate-500/40 bg-slate-950/75 px-2 py-1 text-slate-300">{displayZones.length} hierarchy objects · {inferredCount} inferred</span>
            </>
          ) : (
            <>
              <span className={`rounded border px-2 py-1 ${attentionCount ? 'border-amber-500/40 bg-amber-950/70 text-amber-200' : 'border-emerald-500/30 bg-emerald-950/70 text-emerald-200'}`}>
                {attentionCount ? `${attentionCount} sensor conditions need attention` : 'Sensors within configured bands'}
              </span>
              <span className={`rounded border px-2 py-1 ${inferredCount ? 'border-slate-500/40 bg-slate-950/75 text-slate-300' : 'border-cyan-500/30 bg-slate-950/75 text-cyan-200'}`}>
                {inferredCount ? `${inferredCount} zone layouts inferred` : 'All zone layouts surveyed'}
              </span>
            </>
          )}
        </div>

        <div className="absolute bottom-4 right-4 z-10 font-mono text-[10px] text-aegis-muted pointer-events-none bg-black/60 border border-aegis-primary/30 p-3 rounded">
          <div className="space-y-1">
            {summaryMode === 'layout' ? <p>{displayZones.length} site nodes</p> : <>
              <p>{displayRobots.length} robots</p>
              <p>{displaySensors.length} sensors</p>
              <p>{displayActuators.length} actuators</p>
              <p>{displayZones.length} zones</p>
            </>}
          </div>
        </div>

        <Canvas
          style={{ width: '100%', height: '100%' }}
          camera={{ position: cameraPosition, fov: 55 }}
          fallback={<div role="status" className="flex h-full w-full items-center justify-center bg-slate-950 p-6 text-center text-sm text-amber-200">This device or browser does not support WebGL. Open the scene in a browser with hardware-accelerated graphics enabled.</div>}
          shadows
          dpr={[1, 1.25]}
          gl={{ antialias: true, alpha: false, powerPreference: 'high-performance' }}
          onCreated={(state) => {
            state.gl.setPixelRatio(Math.min(window.devicePixelRatio, 1.25));
            state.gl.toneMapping = THREE.ACESFilmicToneMapping;
            state.gl.toneMappingExposure = 1.0;
            state.gl.outputColorSpace = THREE.SRGBColorSpace;
          }}
        >
          <color attach="background" args={[viewMode === 'wireframe' ? '#1a1a1a' : '#9fc4d7']} />
          <hemisphereLight skyColor="#dce9f4" groundColor="#526b5a" intensity={0.78 * lightIntensity} />
          <ambientLight intensity={0.35 * lightIntensity} />
          <SceneDynamics lightIntensity={lightIntensity} estateSpan={estateSpan} />

          <SceneCameraController
            preset={cameraPreset}
            target={sceneTarget}
            radius={sceneRadius}
            bounds={bounds}
            focusTarget={focusTarget}
            focusRadius={focusRadius}
            zoomLevel={zoomLevel}
            revision={cameraRevision}
            cameraOrbit={cameraOrbit}
            controlsRef={controlsRef}
          />
          <OrbitControls
            ref={controlsRef}
            makeDefault
            enabled={!placementMode}
            enablePan={interactionMode === 'pan' || interactionMode === 'orbit'}
            enableZoom={true}
            enableRotate={interactionMode === 'orbit'}
            enableDamping={true}
            autoRotate={autoRotate}
            autoRotateSpeed={1}
            dampingFactor={0.08}
            zoomSpeed={0.7}
            rotateSpeed={0.45}
            panSpeed={0.65}
            screenSpacePanning={true}
            target={sceneTarget}
          />

          <fog attach="fog" args={[0x9fc4d7, estateSpan * 3, estateSpan * 7]} />

          <mesh
            rotation={[-Math.PI / 2, 0, 0]}
            position={[centerX, -0.02, centerZ]}
            receiveShadow
            onClick={(event) => {
              if (!placementMode) return;
              event.stopPropagation();
              onViewportPlace({ x: event.point.x, z: event.point.z });
            }}
          >
            <planeGeometry args={[groundSize, groundSize]} />
            <meshStandardMaterial
                color={viewMode === 'wireframe' ? '#333333' : '#58744c'}
              roughness={0.95}
              metalness={0.05}
              wireframe={viewMode === 'wireframe'}
            />
          </mesh>
          {sceneLayers.grid && viewMode !== 'wireframe' && (
            <gridHelper
              args={[groundSize, Math.max(8, Math.ceil(groundSize / 20)), '#536d4d', '#70885b']}
              position={[centerX, 0.01, centerZ]}
            />
          )}
          <EstateSiteBoundary siteLayout={siteLayout} />
          {placementPosition && (
            <mesh
              position={[placementPosition.x, placementPosition.y, placementPosition.z]}
              raycast={() => null}
            >
              <boxGeometry args={placementKind === 'zone' ? normalizeBuildingSize(placementSize) : [1.2, 1.2, 1.2]} />
              <meshBasicMaterial color="#22d3ee" wireframe transparent opacity={0.9} />
            </mesh>
          )}

          {sceneLayers.zones && displayZones.map((zone) => {
            const safeZonePosition = normalizeEntityPosition(zone.position);
            const selected = selectedEntity?.type === 'zone' && selectedEntity.id === zone.id;
            return (
              <SceneTransform
                key={zone.id}
                entity={{ ...zone, type: 'zone' }}
                selected={selected}
                canTransform={canTransform}
                transformMode={transformMode}
                gridSnap={gridSnap}
                onCommit={onTransformCommit}
              >
                {!KENNEY_LANDSCAPE_MODELS[zone.scene_asset_id]
                  && !REVIEWED_ASSET_MODEL_URLS[zone.scene_asset_id]
                  && <CoverageZone
                  zone={{ ...zone, position: [0, 0, 0] }}
                  selected={selected}
                  onClick={(event) => handleEntityClick(event, { type: 'zone', id: zone.id, ...zone })}
                />}
                <Building
                  position={[0, 0, 0]}
                  size={zone.size}
                  color={zone.color}
                  name={zone.name}
                  spatialStatus={zone.spatial_status}
                  lengthUnit={zone.length_unit}
                  sceneAssetId={zone.scene_asset_id}
                  sceneAssetOrientation={zone.scene_asset_orientation}
                  showLabels={sceneLayers.labels}
                  showAllLabels={labelDensity === 'all'}
                  selected={selected}
                  onClick={(event) => handleEntityClick(event, { type: 'zone', id: zone.id, ...zone })}
                />
              </SceneTransform>
            );
          })}

          {sceneLayers.connections && <ConnectionLines robots={displayRobots} sensors={displaySensors} />}
          {sceneLayers.trails && <HistoricalTrail samples={historicalTrail} />}
          {sceneLayers.routes && displayRobots.map((robot) => <RobotRouteOverlay key={`route-${robot.id}`} robot={robot} />)}

          {sceneLayers.robots && displayRobots.map((robot) => {
            return (
              <SceneTransform
                key={robot.id}
                entity={{ ...robot, type: 'robot' }}
                selected={selectedEntity?.type === 'robot' && selectedEntity.id === robot.id}
                canTransform={canTransform}
                transformMode={transformMode}
                gridSnap={gridSnap}
                onCommit={onTransformCommit}
              >
                {sceneLayers.alerts && <AssetConditionLabel status={robot.status} lastUpdated={robot.last_updated} selected={selectedEntity?.type === 'robot' && selectedEntity.id === robot.id} />}
                {sceneLayers.source && <AssetSourceLabel asset={robot} />}
                {sceneLayers.alerts && <DeviceStatusRing position={[0, 0, 0]} status={robot.status} color="#34d399" selected={selectedEntity?.type === 'robot' && selectedEntity.id === robot.id} />}
                <Robot
                  position={[0, 0, 0]}
                  id={robot.id}
                  status={robot.status}
                  state={robot.state}
                  name={robot.name}
                  sceneModel={robot.scene_model}
                  selected={selectedEntity?.type === 'robot' && selectedEntity.id === robot.id}
                  onClick={(event) => handleEntityClick(event, { type: 'robot', id: robot.id, ...robot })}
                />
              </SceneTransform>
            );
          })}

          {sceneLayers.sensors && displaySensors.map((sensor) => {
            return (
              <SceneTransform
                key={sensor.id}
                entity={{ ...sensor, type: 'sensor' }}
                selected={selectedEntity?.type === 'sensor' && selectedEntity.id === sensor.id}
                canTransform={canTransform}
                transformMode={transformMode}
                gridSnap={gridSnap}
                onCommit={onTransformCommit}
              >
                {sceneLayers.alerts && <AssetConditionLabel status={sensor.state?.reading_status || sensor.status} lastUpdated={sensor.last_updated} selected={selectedEntity?.type === 'sensor' && selectedEntity.id === sensor.id} />}
                {sceneLayers.source && <AssetSourceLabel asset={sensor} />}
                {sceneLayers.alerts && <DeviceStatusRing position={[0, 0, 0]} status={sensor.state?.reading_status || sensor.status || 'active'} color="#60a5fa" selected={selectedEntity?.type === 'sensor' && selectedEntity.id === sensor.id} />}
                {sceneLayers.coverage && <SensorCoverageOverlay sensor={sensor} />}
                  {sensor.domain_resource
                    ? <DomainResourceNode
                      resource={sensor.domain_resource}
                      name={sensor.name}
                      showLabels={sceneLayers.labels}
                      selected={selectedEntity?.type === 'sensor' && selectedEntity.id === sensor.id}
                      onClick={(event) => handleEntityClick(event, { type: 'sensor', id: sensor.id, ...sensor })}
                    />
                    : <SensorNode
                      position={[0, 0, 0]}
                      type={sensor.sensor_type || sensor.device_type || sensor.type || 'temperature'}
                      sceneModel={sensor.scene_model}
                      value={sensor.state?.value ?? sensor.value}
                      unit={sensor.state?.unit}
                      readingStatus={sensor.state?.reading_status}
                      name={sensor.name}
                      showLabels={sceneLayers.labels}
                      showTelemetry={sceneLayers.telemetry}
                      selected={selectedEntity?.type === 'sensor' && selectedEntity.id === sensor.id}
                      onClick={(event) => handleEntityClick(event, { type: 'sensor', id: sensor.id, ...sensor })}
                    />}
              </SceneTransform>
            );
          })}

          {sceneLayers.actuators && displayActuators.map((actuator) => {
            return (
              <SceneTransform
                key={actuator.id}
                entity={{ ...actuator, type: 'actuator' }}
                selected={selectedEntity?.type === 'actuator' && selectedEntity.id === actuator.id}
                canTransform={canTransform}
                transformMode={transformMode}
                gridSnap={gridSnap}
                onCommit={onTransformCommit}
              >
                {sceneLayers.alerts && <AssetConditionLabel status={actuator.status} lastUpdated={actuator.last_updated} selected={selectedEntity?.type === 'actuator' && selectedEntity.id === actuator.id} />}
                {sceneLayers.source && <AssetSourceLabel asset={actuator} />}
                {sceneLayers.alerts && <DeviceStatusRing position={[0, 0, 0]} status={actuator.state?.output === 'active' ? 'active' : actuator.status} color="#fbbf24" selected={selectedEntity?.type === 'actuator' && selectedEntity.id === actuator.id} />}
                <ActuatorNode position={[0, 0, 0]} rotation={actuator.rotation} status={actuator.status} output={actuator.state?.output} name={actuator.name} deviceType={actuator.device_type || actuator.type} selected={selectedEntity?.type === 'actuator' && selectedEntity.id === actuator.id} showLabels={sceneLayers.labels} sceneModel={actuator.scene_model} onClick={(event) => handleEntityClick(event, { type: 'actuator', id: actuator.id, ...actuator })} />
              </SceneTransform>
            );
          })}
        </Canvas>

        {!hasData && (
          <div className="absolute inset-0 z-20 flex items-center justify-center bg-slate-950/85">
            <div className="rounded-3xl border border-aegis-primary/30 bg-[#070b14]/95 p-6 text-center max-w-xs">
              <p className="text-sm text-aegis-muted">No estate data available.</p>
              <p className="mt-2 text-xs text-slate-400">Real robots, sensors and zones will appear here once data is loaded.</p>
            </div>
          </div>
        )}

        <div className="absolute inset-0 pointer-events-none opacity-5 bg-linear-to-b from-transparent via-aegis-primary to-transparent"></div>
        <div className="absolute top-0 left-0 w-8 h-8 border-t-2 border-l-2 border-aegis-primary/50"></div>
        <div className="absolute top-0 right-0 w-8 h-8 border-t-2 border-r-2 border-aegis-primary/50"></div>
        <div className="absolute bottom-0 left-0 w-8 h-8 border-b-2 border-l-2 border-aegis-primary/50"></div>
        <div className="absolute bottom-0 right-0 w-8 h-8 border-b-2 border-r-2 border-aegis-primary/50"></div>
      </div>

    </div>
  );
};

export default EstateScene;
