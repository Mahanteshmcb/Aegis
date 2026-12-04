import React from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import { EstateScene, getCameraFitDistance } from '../components/3d/EstateScene';
import { dispatchSceneEntitySelection } from '../components/3d/sceneInteractions';

const originalConsoleError = console.error;
let mockFactoryDimensions = null;
const mockLandscapeDimensions = [];
const mockUseGLTF = jest.fn();

const mockCamera = {
  fov: 50,
  position: {
    set: jest.fn(function set() { return this; }),
    addScaledVector: jest.fn(function addScaledVector() { return this; }),
  },
  updateProjectionMatrix: jest.fn(),
  lookAt: jest.fn(),
};

jest.mock('@react-three/fiber', () => {
  const ReactModule = require('react');
  return {
    Canvas: ({ children }) => ReactModule.createElement('div', { 'data-testid': 'scene-canvas' }, children),
    useFrame: jest.fn(),
    useThree: () => ({ camera: mockCamera, size: { width: 800, height: 600 } }),
  };
});

jest.mock('@react-three/drei', () => {
  const ReactModule = require('react');
  const { Group } = require('three');
  const Wrapper = ({ children }) => ReactModule.createElement('div', null, children);
  return {
    Billboard: Wrapper,
    GizmoHelper: Wrapper,
    GizmoViewport: Wrapper,
    Line: () => null,
    OrbitControls: () => null,
    Text: ({ children }) => ReactModule.createElement('span', null, children),
    TransformControls: Wrapper,
    useGLTF: (url) => {
      mockUseGLTF(url);
      return { scene: new Group() };
    },
  };
});

jest.mock('../components/3d/RealisticArchitectureAsset', () => {
  const ReactModule = require('react');
  return function RealisticArchitectureAssetMock({ dimensions }) {
    mockFactoryDimensions = dimensions;
    return ReactModule.createElement('span', {
      'data-testid': 'reviewed-factory-model',
      'data-dimensions': JSON.stringify(dimensions),
    }, 'Reviewed factory facade');
  };
});

jest.mock('../components/3d/EstateEnvironmentAssets', () => {
  const ReactModule = require('react');
  return {
    KenneyNatureAsset: ({ file, dimensions }) => {
      mockLandscapeDimensions.push(dimensions);
      return ReactModule.createElement('span', {
        'data-testid': `kenney-${file}`,
        'data-dimensions': JSON.stringify(dimensions),
      }, file);
    },
  };
});

describe('EstateScene', () => {
  beforeEach(() => {
    mockFactoryDimensions = null;
    mockLandscapeDimensions.length = 0;
    mockUseGLTF.mockClear();
    mockCamera.position.set.mockClear();
    mockCamera.position.addScaledVector.mockClear();
  });

  beforeAll(() => {
    jest.spyOn(console, 'error').mockImplementation((message, ...args) => {
      // React DOM warnings for Three.js primitives are mock-renderer artifacts.
      if (typeof message === 'string' && message.startsWith('Warning:')) return;
      originalConsoleError(message, ...args);
    });
  });

  afterAll(() => {
    console.error.mockRestore();
  });

  it('fits a wide estate by its camera-space bounds instead of its bounding sphere', () => {
    const distance = getCameraFitDistance({
      bounds: { minX: -70, maxX: 70, minY: 0, maxY: 10, minZ: -50, maxZ: 50 },
      target: [0, 5, 0],
      direction: [1, 0.78, 1],
      aspect: 1.6,
      verticalFov: 55,
    });
    const sphereRadius = Math.hypot(70, 5, 50);
    const sphereFitDistance = sphereRadius / Math.sin((55 * Math.PI) / 360) * 1.05;

    expect(distance).toBeGreaterThan(0);
    expect(distance).toBeLessThan(sphereFitDistance * 0.9);
  });

  it('renders and includes the persisted site footprint in the full-estate view', async () => {
    render(
      <EstateScene
        summaryMode="layout"
        siteLayout={{ width_m: 135, depth_m: 90 }}
        zones={[{
          id: 'estate-node-1',
          type: 'zone',
          name: 'Research building',
          position: [0, 0, 0],
          size: [10, 4, 10],
        }]}
      />,
    );

    expect(await screen.findByText('SITE FOOTPRINT · 135 × 90 m · PLANNING CONTEXT')).toBeInTheDocument();
  });

  it.each([
    ['front', 'z', 1],
    ['back', 'z', -1],
    ['top', 'y', 1],
    ['bottom', 'y', -1],
    ['side', 'x', 1],
    ['left', 'x', -1],
  ])('points the %s camera view in the expected direction', async (preset, axis, sign) => {
    render(<EstateScene cameraPreset={preset} />);

    await waitFor(() => expect(mockCamera.position.addScaledVector).toHaveBeenCalled());
    const direction = mockCamera.position.addScaledVector.mock.calls[0][0];
    expect(direction[axis]).toBeDefined();
    expect(Math.sign(direction[axis])).toBe(sign);
  });

  it('orbits camera orientation in response to the numpad orbit offset', async () => {
    render(
      <EstateScene
        cameraPreset="front"
        cameraOrbit={{ azimuth: Math.PI / 12, elevation: Math.PI / 12 }}
      />,
    );

    await waitFor(() => expect(mockCamera.position.addScaledVector).toHaveBeenCalled());
    const direction = mockCamera.position.addScaledVector.mock.calls[0][0];
    expect(direction.x).toBeGreaterThan(0);
    expect(direction.y).toBeGreaterThan(0);
    expect(direction.z).toBeGreaterThan(0);
  });

  it('renders the 3D canvas for a robot asset', async () => {
    render(
      <EstateScene
        robots={[{
          id: 7,
          device_id: 'rover-7',
          name: 'North rover',
          status: 'online',
          position: { x: 1, y: 0, z: 2 },
          state: {},
        }]}
        selectedEntity={{ id: 7, type: 'robot', device_id: 'stale-rover' }}
      />,
    );

    await waitFor(() => expect(screen.getByTestId('scene-canvas')).toBeInTheDocument());
  });

  it('renders the reviewed catalog building model for its estate node', async () => {
    render(
      <EstateScene
        summaryMode="layout"
        zones={[{
          id: 'estate-node-99',
          type: 'zone',
          name: 'R&D Workshop Facade',
          position: [0, 0, 0],
          size: [40, 20, 5],
          scene_asset_id: 'modular-factory-facade',
          spatial_status: 'inferred',
        }]}
        layers={{ zones: true, labels: true }}
      />,
    );

    expect(await screen.findByTestId('reviewed-factory-model')).toHaveAttribute('data-dimensions', '[40,20,5]');
    expect(mockFactoryDimensions).toEqual([40, 20, 5]);
  });

  it('renders the reviewed Kenney landscape catalog models for their estate nodes', async () => {
    const models = [
      ['kenney-oak-tree', 'tree_oak'],
      ['kenney-pine-tree', 'tree_pineTallA'],
      ['kenney-large-bush', 'plant_bushLarge'],
      ['kenney-large-rock', 'rock_largeA'],
      ['kenney-corn-stage-c', 'crops_cornStageC'],
      ['kenney-wheat-stage-b', 'crops_wheatStageB'],
    ];
    render(
      <EstateScene
        summaryMode="layout"
        zones={models.map(([scene_asset_id], index) => ({
          id: `estate-node-${100 + index}`,
          type: 'zone',
          name: scene_asset_id,
          position: [42 + (index * 8), 0, 24],
          size: [4, 7, 4],
          scene_asset_id,
          spatial_status: 'inferred',
        }))}
        layers={{ zones: true, labels: true }}
      />,
    );

    for (const [, fileName] of models) {
      expect(await screen.findByTestId(`kenney-${fileName}`)).toHaveAttribute('data-dimensions', '[4,7,4]');
    }
    expect(mockLandscapeDimensions).toHaveLength(6);
    expect(mockLandscapeDimensions).toEqual(Array.from({ length: 6 }, () => [4, 7, 4]));
  });

  it('loads reviewed equipment and sensor model files for their estate nodes', async () => {
    const models = [
      ['polyhaven-exterior-aircon-unit', '/assets/polyhaven/exterior_aircon_unit/exterior_aircon_unit.gltf'],
      ['polyhaven-portable-generator', '/assets/polyhaven/portable_generator/portable_generator.gltf'],
      ['polyhaven-security-camera-01', '/assets/polyhaven/security_camera_01/security_camera_01.gltf'],
      ['polyhaven-security-camera-02', '/assets/polyhaven/security_camera_02/security_camera_02.gltf'],
      ['polyhaven-retro-multimeter', '/assets/polyhaven/retro_multimeter/retro_multimeter.gltf'],
      ['polyhaven-ceiling-fan', '/assets/polyhaven/ceiling_fan/ceiling_fan.gltf'],
      ['polyhaven-modular-industrial-pipes', '/assets/polyhaven/modular_industrial_pipes_01/modular_industrial_pipes_01.gltf'],
    ];
    render(
      <EstateScene
        summaryMode="layout"
        zones={models.map(([scene_asset_id], index) => ({
          id: `estate-node-${200 + index}`,
          type: 'zone',
          name: scene_asset_id,
          position: [42 + (index * 8), 0, 24],
          size: [2, 1, 1],
          scene_asset_id,
          scene_asset_orientation: scene_asset_id === 'polyhaven-security-camera-01'
            ? { x: -90, y: 0, z: 0 }
            : { x: 0, y: 0, z: 0 },
          spatial_status: 'inferred',
        }))}
        layers={{ zones: true, labels: true }}
      />,
    );

    await waitFor(() => {
      for (const [, url] of models) expect(mockUseGLTF).toHaveBeenCalledWith(url);
    });
  });

  it('uses the saved scene models for operational sensors and actuators', async () => {
    render(
      <EstateScene
        sensors={[{
          id: 'camera-1',
          name: 'Perimeter camera',
          sensor_type: 'camera',
          scene_model: 'polyhaven-security-camera-01',
          position: { x: 1, y: 2, z: 3 },
          state: {},
        }]}
        actuators={[
          {
            id: 'hvac-1',
            name: 'Exterior HVAC',
            scene_model: 'polyhaven-exterior-aircon-unit',
            position: { x: 4, y: 0, z: 5 },
            state: {},
          },
          {
            id: 'generator-1',
            name: 'Backup generator',
            scene_model: 'polyhaven-portable-generator',
            position: { x: 6, y: 0, z: 7 },
            state: {},
          },
        ]}
      />,
    );

    await waitFor(() => {
      expect(mockUseGLTF).toHaveBeenCalledWith('/assets/polyhaven/security_camera_01/security_camera_01.gltf');
      expect(mockUseGLTF).toHaveBeenCalledWith('/assets/polyhaven/exterior_aircon_unit/exterior_aircon_unit.gltf');
      expect(mockUseGLTF).toHaveBeenCalledWith('/assets/polyhaven/portable_generator/portable_generator.gltf');
    });
  });

  it('chooses distinct reviewed models for camera, energy, ventilation, and pump device types', async () => {
    render(
      <EstateScene
        sensors={[
          { id: 'camera-automatic', device_type: 'camera', scene_model: 'procedural', position: [1, 0, 0], state: {} },
          { id: 'meter-automatic', device_type: 'energy_consumption', scene_model: 'procedural', position: [2, 0, 0], state: {} },
        ]}
        actuators={[
          { id: 'fan-automatic', device_type: 'ventilation', scene_model: 'procedural', position: [3, 0, 0], state: {} },
          { id: 'pump-automatic', device_type: 'nutrient_pump', scene_model: 'procedural', position: [4, 0, 0], state: {} },
        ]}
      />,
    );

    await waitFor(() => {
      expect(mockUseGLTF).toHaveBeenCalledWith('/assets/polyhaven/security_camera_01/security_camera_01.gltf');
      expect(mockUseGLTF).toHaveBeenCalledWith('/assets/polyhaven/retro_multimeter/retro_multimeter.gltf');
      expect(mockUseGLTF).toHaveBeenCalledWith('/assets/polyhaven/ceiling_fan/ceiling_fan.gltf');
      expect(mockUseGLTF).toHaveBeenCalledWith('/assets/polyhaven/modular_industrial_pipes_01/modular_industrial_pipes_01.gltf');
    });
  });

  it('labels stale persisted observations instead of presenting them as current', async () => {
    render(
      <EstateScene
        robots={[{
          id: 7,
          device_id: 'stale-rover',
          name: 'Stale rover',
          status: 'online',
          last_updated: '2020-01-01T00:00:00Z',
          adapter_type: 'simulation',
          simulation_enabled: true,
          position: { x: 1, y: 0, z: 2 },
          state: {},
        }]}
      />,
    );

    expect(await screen.findByText('STALE')).toBeInTheDocument();
  });

  it('distinguishes simulation from uncommissioned hardware adapters', async () => {
    render(
      <EstateScene
        robots={[
          {
            id: 7,
            device_id: 'sim-rover',
            name: 'Simulated rover',
            status: 'online',
            adapter_type: 'simulation',
            simulation_enabled: true,
            position: { x: 1, y: 0, z: 2 },
            state: {},
          },
          {
            id: 8,
            device_id: 'physical-rover',
            name: 'Uncommissioned rover',
            status: 'online',
            adapter_type: 'rest',
            simulation_enabled: false,
            commissioned: false,
            position: { x: 3, y: 0, z: 4 },
            state: {},
          },
        ]}
      />,
    );

    expect(await screen.findByText('SIMULATION · ON')).toBeInTheDocument();
    expect(await screen.findByText('REST ADAPTER · NOT COMMISSIONED')).toBeInTheDocument();
  });

  it('forwards selection and stops propagation during placement mode', () => {
    const onSelect = jest.fn();
    const event = { stopPropagation: jest.fn() };
    const entity = { id: '7', type: 'robot', device_id: 'rover-7' };

    dispatchSceneEntitySelection({ event, entity, onSelect, placementMode: false });
    expect(onSelect).toHaveBeenCalledWith(entity, event);
    expect(event.stopPropagation).not.toHaveBeenCalled();

    dispatchSceneEntitySelection({ event, entity, onSelect, placementMode: true });
    expect(onSelect).toHaveBeenCalledTimes(1);
    expect(event.stopPropagation).toHaveBeenCalledTimes(1);
  });
});
