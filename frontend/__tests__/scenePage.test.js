import React from 'react';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import ScenePage, { ACCEPTANCE_VIEWPORT_MATRIX, classifyScenePerformance, getSceneViewportProfile, OPERATOR_CAMERA_PRESETS } from '../pages/3d-scene';

const mockSceneProps = {};
let mockScenePreviewId = '';
const mockUseCurrentUser = jest.fn();

jest.mock('../hooks/useCurrentUser', () => ({
  __esModule: true,
  default: () => mockUseCurrentUser(),
}));

jest.mock('next/dynamic', () => {
  const ReactModule = require('react');
  return () => function DynamicComponentMock(props) {
    if (props.assetId) {
      mockScenePreviewId = props.assetId;
      return ReactModule.createElement('div', {
        role: 'img',
        'aria-label': `${props.assetName} 3D preview`,
        'data-testid': 'scene-asset-preview',
      });
    }

    Object.assign(mockSceneProps, props);
    return ReactModule.createElement('div', { 'data-testid': 'estate-scene' },
      ReactModule.createElement('button', {
        type: 'button',
        onClick: () => props.onEntitySelect({
          id: 11,
          type: 'robot',
          device_id: 'rover-11',
          name: 'Simulated rover',
          status: 'online',
          position: [0, 0, 0],
        }),
      }, 'Select simulated rover'),
      ReactModule.createElement('button', {
        type: 'button',
        onClick: () => props.onEntitySelect({
          id: 12,
          type: 'sensor',
          device_id: 'sensor-12',
          name: 'Simulated sensor',
          status: 'online',
          position: [2, 0, 2],
        }),
      }, 'Select simulated sensor'),
      ReactModule.createElement('button', {
        type: 'button',
        disabled: !props.canTransform,
        onClick: () => props.onTransformCommit(
          {
            id: 11,
            type: 'robot',
            name: 'Simulated rover',
            last_updated: '2026-11-13T00:00:00Z',
          },
          {
            position: [2, 0, 3],
            orientation: { x: 0, y: 90, z: 0 },
          },
        ),
      }, 'Stage simulated move'),
      ReactModule.createElement('button', {
        type: 'button',
        disabled: !props.zones?.length,
        onClick: () => props.onEntitySelect(props.zones[0], {}),
      }, 'Select first layout node'),
      ReactModule.createElement('button', {
        type: 'button',
        disabled: !props.canTransform,
        onClick: () => props.onTransformCommit(props.selectedEntity, {
          position: { x: 8, y: 0, z: -4 },
          orientation: { x: 0, y: 90, z: 0 },
        }),
      }, 'Stage selected layout move'),
    );
  };
});

jest.mock('next/image', () => {
  const ReactModule = require('react');
  return (props) => {
    const imageProps = { ...props };
    delete imageProps.unoptimized;
    return ReactModule.createElement('img', imageProps);
  };
});

jest.mock('../utils/auth', () => ({
  getAuthToken: () => 'scene-test-token',
  getRefreshToken: () => null,
  setAuthToken: jest.fn(),
  setRefreshToken: jest.fn(),
}));

jest.mock('../utils/api', () => ({
  refreshAuthToken: jest.fn(),
}));

jest.mock('../utils/socketClient', () => ({
  initializeSocket: () => ({
    connected: false,
    on: jest.fn(),
    off: jest.fn(),
  }),
}));

jest.mock('next/link', () => {
  const ReactModule = require('react');
  return ({ children, ...props }) => ReactModule.createElement('a', props, children);
});

const initialDevices = [
  {
    id: 11,
    device_id: 'rover-11',
    name: 'Simulated rover',
    kind: 'robot',
    device_type: 'rover',
    zone_id: 9,
    status: 'online',
    adapter_type: 'simulation',
    simulation_enabled: true,
    commissioned: true,
    control_mode: 'manual',
    last_updated: '2026-11-13T00:00:00Z',
    position: { x: 0, y: 0, z: 0 },
    state: {},
  },
  {
    id: 12,
    device_id: 'sensor-12',
    name: 'Simulated sensor',
    kind: 'sensor',
    device_type: 'temperature',
    status: 'online',
    adapter_type: 'simulation',
    simulation_enabled: true,
    commissioned: true,
    control_mode: 'automation',
    last_updated: '2026-11-13T00:00:00Z',
    position: { x: 2, y: 0, z: 2 },
    state: {},
  },
];

const jsonResponse = (body, status = 200) => ({
  ok: status >= 200 && status < 300,
  status,
  json: async () => body,
});

let mockFetch;
let failDeviceLoad;
let failPropertyUpdateConflict;
let estateFlowEnabled;
let estateFlowNodes;
let estateFlowBindings;
let sceneTwinDevices;
let sceneTemplateRecords;
const originalFetch = global.fetch;

beforeEach(() => {
  window.localStorage.removeItem('aegis.scene-keyboard-shortcuts');
  Object.keys(mockSceneProps).forEach((key) => delete mockSceneProps[key]);
  mockScenePreviewId = '';
  window.matchMedia = jest.fn().mockImplementation((query) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener: jest.fn(),
    removeListener: jest.fn(),
    addEventListener: jest.fn(),
    removeEventListener: jest.fn(),
    dispatchEvent: jest.fn(),
  }));
  mockUseCurrentUser.mockReturnValue({
    user: { role: 'operator', permissions: ['devices.control', 'devices.manage'] },
    token: 'scene-test-token',
  });
  failDeviceLoad = false;
  failPropertyUpdateConflict = false;
  estateFlowEnabled = false;
  estateFlowNodes = [];
  estateFlowBindings = [];
  sceneTwinDevices = initialDevices.map((device) => ({ ...device }));
  sceneTemplateRecords = [];
  mockFetch = jest.fn(async (url, options = {}) => {
    if (url.endsWith('/api/v1/scene/templates') && !options.method) {
      return jsonResponse(sceneTemplateRecords);
    }
    if (url.endsWith('/api/v1/scene/templates') && options.method === 'POST') {
      const created = { id: sceneTemplateRecords.length + 1, ...JSON.parse(options.body), updated_at: '2026-11-28T12:00:00Z' };
      sceneTemplateRecords = [...sceneTemplateRecords, created];
      return jsonResponse(created, 201);
    }
    if (/\/api\/v1\/scene\/templates\/\d+$/.test(url) && options.method === 'PUT') {
      const id = Number(url.split('/').pop());
      const updated = { id, ...JSON.parse(options.body), updated_at: '2026-11-28T12:00:01Z' };
      sceneTemplateRecords = sceneTemplateRecords.map((template) => template.id === id ? updated : template);
      return jsonResponse(updated);
    }
    if (/\/api\/v1\/scene\/templates\/\d+$/.test(url) && options.method === 'DELETE') {
      const id = Number(url.split('/').pop());
      sceneTemplateRecords = sceneTemplateRecords.filter((template) => template.id !== id);
      return jsonResponse({ deleted: true, id });
    }
    if (url.endsWith('/scene/bookmarks') && options.method === 'POST') {
      return jsonResponse({ id: 1, ...JSON.parse(options.body) });
    }
    if (url.endsWith('/scene/bookmarks') && !options.method) return jsonResponse([]);
    if (estateFlowEnabled && url.endsWith('/api/v1/estate-layout') && !options.method) return jsonResponse([]);
    if (estateFlowEnabled && url.endsWith('/api/v1/estate-layout/templates') && !options.method) {
      return jsonResponse([{ id: 'blank', name: 'Blank Site', category: 'building' }]);
    }
    if (estateFlowEnabled && url.endsWith('/api/v1/estate-layout/assets') && !options.method) {
      return jsonResponse({ assets: [
        {
          id: 'modular-factory-facade',
          name: 'Modular factory facade',
          category: 'building',
          description: 'Reusable industrial facade; not a surveyed building.',
          dimensions_m: { x: 53.33, y: 29, z: 5.356 },
          source: 'Poly Haven',
          source_url: 'https://polyhaven.com/a/modular_factory_facade',
          license: 'CC0 1.0 Universal',
          license_url: 'https://polyhaven.com/license',
          review_status: 'license-reviewed',
          format: 'gltf',
          thumbnail: '/assets/polyhaven/modular_factory_facade/modular_factory_facade_thumbnail.webp',
        },
        {
          id: 'kenney-oak-tree',
          name: 'Oak tree',
          category: 'landscape',
          description: 'Stylized reusable landscape tree.',
          dimensions_m: { x: 3.66, y: 7, z: 4.22 },
          source: 'Kenney Nature Kit 2.1',
          source_url: 'https://kenney.nl/assets/nature-kit',
          license: 'CC0 1.0 Universal',
          license_url: 'https://creativecommons.org/publicdomain/zero/1.0/',
          review_status: 'license-reviewed',
          format: 'glb',
          thumbnail: '/assets/kenney/nature-kit/Isometric/tree_oak_NE.png',
        },
        {
          id: 'polyhaven-security-camera-01',
          name: 'Security camera 01',
          category: 'sensor',
          description: 'Wall-mounted CCTV visual model.',
          dimensions_m: { x: 0.17, y: 0.554, z: 0.286 },
          source: 'Poly Haven',
          source_url: 'https://polyhaven.com/a/security_camera_01',
          license: 'CC0 1.0 Universal',
          license_url: 'https://polyhaven.com/license',
          review_status: 'license-reviewed',
          format: 'gltf',
          thumbnail: '/assets/polyhaven/security_camera_01/security_camera_01_thumbnail.webp',
          supported_kinds: ['sensor'],
          model_orientation: { x: -90, y: 0, z: 0 },
        },
        {
          id: 'polyhaven-covered-car',
          name: 'Covered car',
          category: 'vehicle',
          description: 'Illustrative covered vehicle, not a specific fleet asset.',
          dimensions_m: { x: 1.789, y: 1.411, z: 4.38 },
          source: 'Poly Haven',
          source_url: 'https://polyhaven.com/a/covered_car',
          license: 'CC0 1.0 Universal',
          license_url: 'https://polyhaven.com/license',
          review_status: 'license-reviewed',
          format: 'gltf',
          thumbnail: '/assets/polyhaven/covered_car/covered_car_thumbnail.webp',
          supported_kinds: ['robot'],
        },
      ] });
    }
    if (estateFlowEnabled && url.endsWith('/api/v1/estate-layout/templates/blank/instantiate')) {
      return jsonResponse({
        estate: { id: 55, name: 'Test Campus', layout: {} },
        nodes: estateFlowNodes,
      });
    }
    if (estateFlowEnabled && url.endsWith('/api/v1/estate-layout/55/tree')) {
      return jsonResponse({ estate: { id: 55, name: 'Test Campus', layout: {} }, nodes: estateFlowNodes });
    }
    if (estateFlowEnabled && url.endsWith('/api/v1/estate-layout/55/categories')) return jsonResponse({ categories: [] });
    if (estateFlowEnabled && url.endsWith('/api/v1/estate-layout/55/operational-bindings')) {
      return jsonResponse({ bindings: estateFlowBindings });
    }
    if (estateFlowEnabled && url.endsWith('/api/v1/estate-layout/55/coordinate-reference')) {
      return jsonResponse({ coordinate_reference: null });
    }
    if (estateFlowEnabled && /\/api\/v1\/estate-layout\/nodes\/\d+$/.test(url) && options.method === 'PUT') {
      const request = JSON.parse(options.body);
      const nodeId = Number(url.split('/').pop());
      const currentNode = estateFlowNodes.find((node) => node.id === nodeId);
      const updatedNode = {
        ...currentNode,
        position: request.position || currentNode.position,
        dimensions: request.dimensions || currentNode.dimensions,
        updated_at: '2026-11-28T12:00:01',
        metadata: {
          ...currentNode.metadata,
          orientation: request.orientation || currentNode.metadata.orientation,
          spatial_status: request.spatial_status || currentNode.metadata.spatial_status,
          coordinate_system: request.coordinate_system || currentNode.metadata.coordinate_system,
          length_unit: request.length_unit || currentNode.metadata.length_unit,
        },
      };
      estateFlowNodes = estateFlowNodes.map((node) => node.id === nodeId ? updatedNode : node);
      const canonicalTwinId = currentNode.metadata.canonical_twin_id;
      if (canonicalTwinId && request.expected_canonical_twin_updated_at) {
        sceneTwinDevices = sceneTwinDevices.map((device) => (
          device.device_id === canonicalTwinId
            ? {
              ...device,
              position: request.position,
              orientation: request.orientation,
              last_updated: '2026-11-28T12:00:02',
            }
            : device
        ));
        estateFlowBindings = estateFlowBindings.map((binding) => (
          binding.estate_node_id === nodeId
            ? {
              ...binding,
              position: request.position,
              orientation: request.orientation,
              last_updated: '2026-11-28T12:00:02',
            }
            : binding
        ));
      }
      return jsonResponse(updatedNode);
    }
    if (estateFlowEnabled && url.includes('/api/v1/estate-layout/55/assets/') && url.endsWith('/instances') && options.method === 'POST') {
      const request = JSON.parse(options.body);
      estateFlowNodes = [...estateFlowNodes, {
        id: 900 + estateFlowNodes.length,
        node_type: request.asset_id === 'kenney-oak-tree'
          ? 'landscape'
          : request.asset_id === 'polyhaven-security-camera-01' ? 'sensor'
            : request.asset_id === 'polyhaven-covered-car' ? 'vehicle' : 'building',
        name: request.name,
        position: request.position,
        dimensions: request.dimensions,
        metadata: {
          canonical_twin_id: request.canonical_twin_id,
          scene_asset: {
            id: request.asset_id,
            license: 'CC0 1.0 Universal',
            review_status: 'license-reviewed',
            model_orientation: request.asset_id === 'polyhaven-security-camera-01'
              ? { x: -90, y: 0, z: 0 }
              : { x: 0, y: 0, z: 0 },
          },
        },
      }];
      return jsonResponse({ estate: { id: 55, name: 'Test Campus', layout: {} }, nodes: estateFlowNodes });
    }
    if (url.endsWith('/digital-twin/devices') && options.method === 'PUT') {
      return jsonResponse({ ...initialDevices[0], position: { x: 2, y: 0, z: 3 } });
    }
    if (url.endsWith('/digital-twin/devices/11') && options.method === 'PUT') {
      if (failPropertyUpdateConflict) {
        return jsonResponse({ detail: 'The asset changed; reload and retry.' }, 409);
      }
      return jsonResponse({ ...initialDevices[0], ...JSON.parse(options.body) });
    }
    if (url.endsWith('/digital-twin/devices/12/simulation-reading') && options.method === 'POST') {
      const request = JSON.parse(options.body);
      return jsonResponse({
        device: {
          ...initialDevices[1],
          state: { value: request.value, unit: request.unit, source: 'simulation' },
          last_updated: '2026-11-28T12:00:02Z',
        },
        telemetry: { ...request, source: 'simulation' },
      });
    }
    if (url.endsWith('/digital-twin/devices')) {
      return failDeviceLoad
        ? jsonResponse({ detail: 'Twin service unavailable' }, 503)
        : jsonResponse(sceneTwinDevices);
    }
    if (url.endsWith('/zones')) return jsonResponse([
      { id: 9, name: 'North Greenhouse', position: [0, 0, 0], size: [36, 8, 24] },
      { id: 10, name: 'Water Vault', position: [48, 0, 0], size: [36, 8, 24] },
    ]);
    if (url.endsWith('/digital-twin/safety-status')) return jsonResponse({ blocked: false });
    return jsonResponse({});
  });
  global.fetch = mockFetch;
});

afterEach(() => {
  jest.restoreAllMocks();
  global.fetch = originalFetch;
});

describe('3D scene page acceptance', () => {
  beforeEach(() => {
    Object.defineProperty(window.navigator, 'onLine', {
      configurable: true,
      value: true,
    });
  });

  it('exposes the four operator context camera views', () => {
    expect(OPERATOR_CAMERA_PRESETS.map((preset) => preset.id)).toEqual([
      'geographic',
      'estate-overview',
      'building-exterior',
      'asset-inspector',
    ]);
  });

  it('defines the approved 1024, 1280, 1440, and tablet viewport matrix', () => {
    expect(ACCEPTANCE_VIEWPORT_MATRIX.map((viewport) => viewport.id)).toEqual([
      '1024-desktop',
      '1280-desktop',
      '1440-desktop',
      'tablet',
    ]);
  });

  it('classifies viewport profiles and low-performance samples without fabricating measurements', () => {
    expect(getSceneViewportProfile(1280, 720)).toMatchObject({
      kind: 'desktop-1280',
      width: 1280,
      height: 720,
    });
    expect(getSceneViewportProfile(820, 1180)).toMatchObject({
      kind: 'tablet',
      touch_target_min_px: 44,
    });
    expect(classifyScenePerformance({ frame_rate_fps: 28, interaction_latency_ms: null })).toMatchObject({
      low_performance: true,
      below_fps_budget: true,
    });
    expect(classifyScenePerformance({ frame_rate_fps: 60, interaction_latency_ms: 180 })).toEqual({
      low_performance: false,
      below_fps_budget: false,
      outside_interaction_budget: false,
    });
  });

  it('shows the reduced-motion status from the browser preference', async () => {
    window.matchMedia = jest.fn().mockImplementation((query) => ({
      matches: query === '(prefers-reduced-motion: reduce)',
      media: query,
      onchange: null,
      addListener: jest.fn(),
      removeListener: jest.fn(),
      addEventListener: jest.fn(),
      removeEventListener: jest.fn(),
      dispatchEvent: jest.fn(),
    }));

    render(<ScenePage />);

    expect(await screen.findByText('Reduced motion')).toBeInTheDocument();
  });

  it('shows an offline browser interruption without changing the scene data model', async () => {
    Object.defineProperty(window.navigator, 'onLine', {
      configurable: true,
      value: false,
    });
    render(<ScenePage />);

    expect(await screen.findByRole('alert')).toHaveTextContent('Browser is offline');
  });

  it('only shows scene-edit controls to users with management authority', async () => {
    mockUseCurrentUser.mockReturnValue({
      user: { role: 'viewer', permissions: [] },
      token: 'scene-test-token',
    });

    render(<ScenePage />);

    await screen.findAllByTestId('estate-scene');
    expect(screen.queryByRole('button', { name: 'Edit scene' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Stage simulated move' })).toBeDisabled();
  });

  it('opens the creation form in the properties dock and applies a type-specific camera preset', async () => {
    render(<ScenePage />);

    await screen.findByTestId('estate-scene');
    fireEvent.click(screen.getByRole('button', { name: 'Edit scene' }));
    fireEvent.click(screen.getByRole('button', { name: 'Add asset' }));
    expect(screen.getByLabelText('Scene properties').querySelector('form')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Apply scene template'), {
      target: { value: 'builtin:security-camera' },
    });
    expect(screen.getByLabelText('Device type')).toHaveValue('camera');
    expect(screen.getByLabelText('New asset scene model')).toHaveValue('polyhaven-security-camera-01');
    expect(screen.getByLabelText('Scene properties').querySelector('form')).toBeInTheDocument();
  });

  it('switches the compact workspace to properties after selecting an object in the viewport', async () => {
    render(<ScenePage />);

    await screen.findByTestId('estate-scene');
    const workspaceTabs = screen.getByRole('group', { name: 'Scene workspace panels' });
    expect(within(workspaceTabs).getByRole('button', { name: 'Viewport' })).toHaveAttribute('aria-pressed', 'true');
    fireEvent.click(screen.getByRole('button', { name: 'Select simulated sensor' }));
    expect(within(workspaceTabs).getByRole('button', { name: 'Properties' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('heading', { name: 'Simulated sensor' })).toBeInTheDocument();
  });

  it('opens full selected-object editing directly from the properties panel', async () => {
    render(<ScenePage />);

    await screen.findByTestId('estate-scene');
    fireEvent.click(screen.getByRole('button', { name: 'Select simulated sensor' }));
    fireEvent.click(screen.getByRole('button', { name: /Edit full properties/ }));

    expect(screen.getByLabelText('Name')).toHaveValue('Simulated sensor');
    expect(screen.getByRole('button', { name: 'Exit edit mode' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('shows configured water assets in the scene properties without enabling hardware editing', async () => {
    const fetchDefault = mockFetch.getMockImplementation();
    mockFetch.mockImplementation((url, options = {}) => {
      if (url.endsWith('/api/v1/water/collection')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => [{
            id: 8,
            system_name: 'North roof tank',
            collection_type: 'rainfall',
            capacity_liters: 1200,
            current_volume_liters: 300,
            active: true,
            location: 'North roof',
          }],
        });
      }
      return fetchDefault(url, options);
    });

    render(<ScenePage />);
    await screen.findByTestId('estate-scene');
    const assetButtons = await screen.findAllByRole('button', { name: /North roof tank/ });
    fireEvent.click(assetButtons[assetButtons.length - 1]);

    expect(screen.getByRole('heading', { name: 'Water collection' })).toBeInTheDocument();
    expect(screen.getByText(/no live telemetry or physical connection/i)).toBeInTheDocument();
    expect(screen.getByText('300 / 1200 L')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Edit in water dashboard' })).toHaveAttribute('href', '/water-dashboard');
    expect(screen.queryByRole('button', { name: /Edit full properties/ })).not.toBeInTheDocument();
  });

  it('labels generated CCTV visualization as synthetic rather than physical footage', async () => {
    sceneTwinDevices = initialDevices.map((device) => (
      device.id === 12 ? { ...device, device_type: 'camera' } : { ...device }
    ));
    render(<ScenePage />);

    await screen.findByTestId('estate-scene');
    fireEvent.click(screen.getByRole('button', { name: 'Select simulated sensor' }));

    expect(await screen.findByRole('img', { name: 'Synthetic CCTV demo preview' })).toBeInTheDocument();
    expect(screen.getByText('Generated scene preview for UI testing; it is not footage from this camera or a physical device.')).toBeInTheDocument();
  });

  it('saves, updates, and deletes tenant scene templates from the dock', async () => {
    const confirm = jest.spyOn(window, 'confirm').mockReturnValue(true);
    render(<ScenePage />);

    await screen.findByTestId('estate-scene');
    fireEvent.click(screen.getByRole('button', { name: 'Edit scene' }));
    fireEvent.click(screen.getByRole('button', { name: 'Add asset' }));
    fireEvent.change(screen.getByLabelText('Apply scene template'), {
      target: { value: 'builtin:security-camera' },
    });
    fireEvent.click(screen.getByText('Save or manage tenant templates'));
    fireEvent.change(screen.getByLabelText('Scene template name'), { target: { value: 'Gate camera' } });
    fireEvent.change(screen.getByLabelText('Scene template category'), { target: { value: 'Perimeter security' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save as template' }));

    await waitFor(() => expect(sceneTemplateRecords).toHaveLength(1));
    expect(sceneTemplateRecords[0]).toMatchObject({
      template_type: 'device',
      name: 'Gate camera',
      category: 'Perimeter security',
      config: { kind: 'sensor', device_type: 'camera' },
    });

    fireEvent.change(screen.getByLabelText('Device type'), { target: { value: 'thermal_camera' } });
    fireEvent.click(screen.getByRole('button', { name: 'Update template' }));
    await waitFor(() => expect(sceneTemplateRecords[0].config.device_type).toBe('thermal_camera'));

    await waitFor(() => expect(screen.getByRole('button', { name: 'Delete template' })).toBeEnabled());
    fireEvent.click(screen.getByRole('button', { name: 'Delete template' }));
    await waitFor(() => expect(sceneTemplateRecords).toHaveLength(0));
    expect(confirm).toHaveBeenCalledWith(expect.stringContaining('Gate camera'));
  });

  it('lets authorized layout editors add and render reviewed building and landscape models', async () => {
    estateFlowEnabled = true;
    mockUseCurrentUser.mockReturnValue({
      user: { role: 'operator', permissions: ['zones.manage'] },
      token: 'scene-test-token',
    });

    render(<ScenePage />);
    fireEvent.click(screen.getByText('Site setup, saved views, and accessibility settings'));
    const createSiteButton = await screen.findByRole('button', { name: 'Create site' });
    await waitFor(() => expect(createSiteButton).toBeEnabled());
    fireEvent.click(createSiteButton);
    fireEvent.click(await screen.findByRole('button', { name: 'Edit layout' }));
    expect(await screen.findByRole('img', { name: 'Modular factory facade 3D preview' })).toBeInTheDocument();
    const facadeCard = screen.getByText('Modular factory facade').closest('li');
    expect(screen.getByAltText('Modular factory facade thumbnail')).toHaveAttribute(
      'src',
      '/assets/polyhaven/modular_factory_facade/modular_factory_facade_thumbnail.webp',
    );
    expect(within(facadeCard).getByRole('link', { name: 'Poly Haven' })).toHaveAttribute(
      'href',
      'https://polyhaven.com/a/modular_factory_facade',
    );
    expect(within(facadeCard).getByRole('link', { name: 'CC0 1.0 Universal' })).toHaveAttribute(
      'rel',
      'noopener noreferrer',
    );
    fireEvent.click(screen.getByRole('button', { name: 'Preview Oak tree' }));
    expect(await screen.findByRole('img', { name: 'Oak tree 3D preview' })).toBeInTheDocument();
    expect(mockScenePreviewId).toBe('kenney-oak-tree');
    fireEvent.change(screen.getByLabelText('Scene asset instance name'), { target: { value: 'R&D Workshop' } });
    fireEvent.click(within(facadeCard).getByRole('button', { name: 'Add to site' }));

    expect(await screen.findByText(/Modular factory facade added as an inferred site-layout asset/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'R&D Workshop' })).toBeInTheDocument();
    await waitFor(() => {
      expect(mockSceneProps.zones).toEqual(expect.arrayContaining([
        expect.objectContaining({ scene_asset_id: 'modular-factory-facade' }),
      ]));
    });

    fireEvent.change(screen.getByLabelText('Search scene asset catalog'), { target: { value: 'Oak tree' } });
    const treeCard = screen.getByText('Oak tree').closest('li');
    fireEvent.change(screen.getByLabelText('Scene asset instance name'), { target: { value: 'North Gate Oak' } });
    fireEvent.click(within(treeCard).getByRole('button', { name: 'Add to site' }));

    expect(await screen.findByText(/Oak tree added as an inferred site-layout asset/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'North Gate Oak' })).toBeInTheDocument();
    await waitFor(() => {
      expect(mockSceneProps.zones).toEqual(expect.arrayContaining([
        expect.objectContaining({ scene_asset_id: 'kenney-oak-tree' }),
      ]));
    });
    const placementCall = mockFetch.mock.calls.find(([url, options]) => (
      url.endsWith('/api/v1/estate-layout/55/assets/modular-factory-facade/instances')
      && options.method === 'POST'
    ));
    expect(JSON.parse(placementCall[1].body)).toMatchObject({
      asset_id: 'modular-factory-facade',
      name: 'R&D Workshop',
      dimensions: { x: 53.33, y: 29, z: 5.356 },
    });
    const treePlacementCall = mockFetch.mock.calls.find(([url, options]) => (
      url.endsWith('/api/v1/estate-layout/55/assets/kenney-oak-tree/instances')
      && options.method === 'POST'
    ));
    expect(JSON.parse(treePlacementCall[1].body)).toMatchObject({
      asset_id: 'kenney-oak-tree',
      name: 'North Gate Oak',
      position: { x: 42, y: 0, z: 24 },
      dimensions: { x: 3.66, y: 7, z: 4.22 },
    });

    fireEvent.change(screen.getByLabelText('Search scene asset catalog'), { target: { value: 'Security camera' } });
    const cameraCard = screen.getByText('Security camera 01').closest('li');
    expect(within(cameraCard).getByAltText('Security camera 01 thumbnail')).toHaveAttribute(
      'src',
      '/assets/polyhaven/security_camera_01/security_camera_01_thumbnail.webp',
    );
    fireEvent.change(within(cameraCard).getByLabelText('Twin for Security camera 01'), { target: { value: 'sensor-12' } });
    fireEvent.click(within(cameraCard).getByRole('button', { name: 'Preview Security camera 01' }));
    expect(await screen.findByRole('img', { name: 'Security camera 01 3D preview' })).toBeInTheDocument();
    expect(mockScenePreviewId).toBe('polyhaven-security-camera-01');
    fireEvent.change(screen.getByLabelText('Scene asset instance name'), { target: { value: 'West Gate Camera' } });
    fireEvent.click(within(cameraCard).getByRole('button', { name: 'Add to site' }));

    expect(await screen.findByText(/Security camera 01 added as an inferred site-layout asset/)).toBeInTheDocument();
    const cameraPlacementCall = mockFetch.mock.calls.find(([url, options]) => (
      url.endsWith('/api/v1/estate-layout/55/assets/polyhaven-security-camera-01/instances')
      && options.method === 'POST'
    ));
    expect(JSON.parse(cameraPlacementCall[1].body)).toMatchObject({
      asset_id: 'polyhaven-security-camera-01',
      canonical_twin_id: 'sensor-12',
      name: 'West Gate Camera',
    });

    fireEvent.change(screen.getByLabelText('Search scene asset catalog'), { target: { value: 'Covered car' } });
    const vehicleCard = screen.getByText('Covered car').closest('li');
    expect(within(vehicleCard).getByAltText('Covered car thumbnail')).toHaveAttribute(
      'src',
      '/assets/polyhaven/covered_car/covered_car_thumbnail.webp',
    );
    fireEvent.change(within(vehicleCard).getByLabelText('Twin for Covered car'), { target: { value: 'rover-11' } });
    fireEvent.click(within(vehicleCard).getByRole('button', { name: 'Preview Covered car' }));
    expect(await screen.findByRole('img', { name: 'Covered car 3D preview' })).toBeInTheDocument();
    expect(mockScenePreviewId).toBe('polyhaven-covered-car');
    fireEvent.change(screen.getByLabelText('Scene asset instance name'), { target: { value: 'Yard vehicle' } });
    fireEvent.click(within(vehicleCard).getByRole('button', { name: 'Add to site' }));

    expect(await screen.findByText(/Covered car added as an inferred site-layout asset/)).toBeInTheDocument();
    await waitFor(() => {
      expect(mockSceneProps.zones).toEqual(expect.arrayContaining([
        expect.objectContaining({ scene_asset_id: 'polyhaven-covered-car' }),
      ]));
    });
    const vehiclePlacementCall = mockFetch.mock.calls.find(([url, options]) => (
      url.endsWith('/api/v1/estate-layout/55/assets/polyhaven-covered-car/instances')
      && options.method === 'POST'
    ));
    expect(JSON.parse(vehiclePlacementCall[1].body)).toMatchObject({
      asset_id: 'polyhaven-covered-car',
      canonical_twin_id: 'rover-11',
      name: 'Yard vehicle',
      dimensions: { x: 1.789, y: 1.411, z: 4.38 },
    });
  });

  it('saves a linked layout transform with both revisions and refreshes the canonical twin', async () => {
    estateFlowEnabled = true;
    const nodeUpdatedAt = '2026-11-28T11:00:00';
    const twinUpdatedAt = '2026-11-28T11:00:00';
    estateFlowNodes = [{
      id: 901,
      estate_id: 55,
      node_type: 'asset',
      name: 'Linked rover model',
      position: { x: 1, y: 0, z: 2 },
      dimensions: { x: 2, y: 1, z: 2 },
      updated_at: nodeUpdatedAt,
      metadata: {
        canonical_twin_id: 'rover-11',
        spatial_status: 'surveyed',
        coordinate_system: 'site-local',
        length_unit: 'm',
        orientation: { x: 0, y: 0, z: 0 },
      },
    }];
    estateFlowBindings = [{
      estate_node_id: 901,
      canonical_twin_id: 'rover-11',
      state: 'bound',
      last_updated: twinUpdatedAt,
      source: 'simulation',
      position: { x: 1, y: 0, z: 2 },
      orientation: { x: 0, y: 0, z: 0 },
    }];
    mockUseCurrentUser.mockReturnValue({
      user: { role: 'operator', permissions: ['zones.manage', 'devices.manage'] },
      token: 'scene-test-token',
    });

    render(<ScenePage />);
    fireEvent.click(screen.getByText('Site setup, saved views, and accessibility settings'));
    const createSiteButton = await screen.findByRole('button', { name: 'Create site' });
    await waitFor(() => expect(createSiteButton).toBeEnabled());
    fireEvent.click(createSiteButton);
    fireEvent.click(await screen.findByRole('button', { name: 'Edit layout' }));
    expect(screen.getByText(/select a linked object to inspect its twin reference/i)).toBeInTheDocument();
    await screen.findAllByTestId('estate-scene');
    const selectNodeButtons = screen.getAllByRole('button', { name: 'Select first layout node' });
    fireEvent.click(selectNodeButtons.find((button) => !button.disabled));
    expect(within(screen.getByRole('complementary', { name: 'Scene properties' })).getByText('asset · surveyed')).toBeInTheDocument();
    await waitFor(() => expect(
      screen.getAllByRole('button', { name: 'Stage selected layout move' }).some((button) => !button.disabled),
    ).toBe(true));
    const stageButton = screen.getAllByRole('button', { name: 'Stage selected layout move' })
      .find((button) => !button.disabled);
    fireEvent.click(stageButton);
    fireEvent.click((await screen.findAllByRole('button', { name: 'Save edits (1)' }))[0]);

    expect(await screen.findByText('1 scene edit(s) saved.')).toBeInTheDocument();
    const updateCall = mockFetch.mock.calls.find(([url, options]) => (
      url.endsWith('/api/v1/estate-layout/nodes/901') && options.method === 'PUT'
    ));
    expect(JSON.parse(updateCall[1].body)).toMatchObject({
      expected_updated_at: nodeUpdatedAt,
      expected_canonical_twin_updated_at: twinUpdatedAt,
      position: { x: 8, y: 0, z: -4 },
      orientation: { x: 0, y: 90, z: 0 },
      spatial_status: 'inferred',
      coordinate_system: 'site-local',
      length_unit: 'm',
    });
    expect(sceneTwinDevices.find((device) => device.device_id === 'rover-11').position)
      .toEqual({ x: 8, y: 0, z: -4 });
    expect(estateFlowBindings[0].last_updated).toBe('2026-11-28T12:00:02');
  });

  it('updates visible scene assets and layers when their controls change', async () => {
    render(<ScenePage />);

    await screen.findByText(/2 of 2 assets/);
    fireEvent.change(screen.getByLabelText('Filter by type'), { target: { value: 'robot' } });

    await waitFor(() => {
      expect(mockSceneProps.robots).toHaveLength(1);
      expect(mockSceneProps.sensors).toHaveLength(0);
    });
    expect(screen.getByText(/1 of 2 assets/)).toBeInTheDocument();

    const layerToggles = [
      ['Zone footprints', 'zones', true],
      ['Labels', 'labels', true],
      ['Robots', 'robots', true],
      ['Sensors', 'sensors', true],
      ['Actuators', 'actuators', true],
      ['Proximity guides (illustrative)', 'connections', false],
      ['Coordinate grid', 'grid', true],
      ['Alert/status overlay', 'alerts', true],
      ['Current sensor readings', 'telemetry', false],
      ['Simulation / adapter source', 'source', true],
    ];
    layerToggles.forEach(([label, key, initialValue]) => {
      fireEvent.click(screen.getByLabelText(label));
      expect(mockSceneProps.layers[key]).toBe(!initialValue);
    });
  });

  it('remembers when scene shortcuts are disabled and keeps toolbar controls usable', async () => {
    const first = render(<ScenePage />);
    await screen.findByTestId('estate-scene');
    fireEvent.click(screen.getByText('Site setup, saved views, and accessibility settings'));
    const toggle = screen.getByRole('checkbox', { name: 'Scene keyboard shortcuts' });
    expect(toggle).toBeChecked();
    fireEvent.click(toggle);
    first.unmount();

    render(<ScenePage />);
    await screen.findByTestId('estate-scene');
    fireEvent.click(screen.getByText('Site setup, saved views, and accessibility settings'));
    const restoredToggle = screen.getByRole('checkbox', { name: 'Scene keyboard shortcuts' });
    expect(restoredToggle).not.toBeChecked();
    fireEvent.keyDown(window, { key: '2' });
    expect(screen.queryByText(/last preset front/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByText('Camera and transform tools'));
    fireEvent.click(within(screen.getByRole('group', { name: 'Camera preset' }))
      .getByRole('button', { name: 'front', exact: false }));
    expect(screen.getByText(/last preset front/)).toBeInTheDocument();
    fireEvent.click(restoredToggle);
    fireEvent.keyDown(window, { key: '1' });
    expect(screen.getByText(/last preset top/)).toBeInTheDocument();
  });

  it('supports keyboard camera shortcuts and exposes selected asset details', async () => {
    render(<ScenePage />);

    await screen.findByTestId('estate-scene');
    fireEvent.keyDown(window, { key: '2' });
    expect(screen.getByText(/last preset front/)).toBeInTheDocument();
    fireEvent.keyDown(window, { key: '1', code: 'Numpad1' });
    expect(screen.getByText(/last preset front/)).toBeInTheDocument();
    fireEvent.keyDown(window, { key: '1', code: 'Numpad1', ctrlKey: true });
    expect(screen.getByText(/last preset back/)).toBeInTheDocument();
    fireEvent.keyDown(window, { key: '7', code: 'Numpad7' });
    expect(screen.getByText(/last preset top/)).toBeInTheDocument();
    fireEvent.keyDown(window, { key: '7', code: 'Numpad7', ctrlKey: true });
    expect(screen.getByText(/last preset bottom/)).toBeInTheDocument();
    fireEvent.keyDown(window, { key: '3', code: 'Numpad3' });
    expect(screen.getByText(/last preset side/)).toBeInTheDocument();
    fireEvent.keyDown(window, { key: '3', code: 'Numpad3', ctrlKey: true });
    expect(screen.getByText(/last preset left/)).toBeInTheDocument();
    fireEvent.keyDown(window, { key: '2', code: 'Numpad2' });
    expect(mockSceneProps.cameraOrbit.elevation).toBeLessThan(0);
    fireEvent.keyDown(window, { key: '8', code: 'Numpad8' });
    expect(mockSceneProps.cameraOrbit.elevation).toBe(0);
    fireEvent.keyDown(window, { key: '4', code: 'Numpad4' });
    expect(mockSceneProps.cameraOrbit.azimuth).toBeLessThan(0);
    fireEvent.keyDown(window, { key: '6', code: 'Numpad6' });
    expect(mockSceneProps.cameraOrbit.azimuth).toBe(0);

    fireEvent.click(screen.getByRole('button', { name: 'Select simulated rover' }));
    expect(await screen.findByRole('region', { name: 'Selected asset operations' })).toHaveTextContent('rover-11');
    expect(screen.getByRole('heading', { name: 'Simulated rover' })).toBeInTheDocument();
  });

  it('lets customers edit a simulated sensor reading and posts it as simulation data', async () => {
    render(<ScenePage />);

    await screen.findByTestId('estate-scene');
    fireEvent.click(screen.getByRole('button', { name: 'Select simulated sensor' }));

    fireEvent.change(screen.getByLabelText('Simulated reading value'), { target: { value: '24.5' } });
    fireEvent.change(screen.getByLabelText('Simulated reading unit'), { target: { value: '°C' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save simulated reading' }));

    expect(await screen.findByText('Saved simulated reading to the device state and persisted telemetry history.')).toBeInTheDocument();
    const request = mockFetch.mock.calls.find(([url, options]) => (
      url.endsWith('/digital-twin/devices/12/simulation-reading') && options.method === 'POST'
    ));
    expect(JSON.parse(request[1].body)).toEqual({
      expected_last_updated: '2026-11-13T00:00:00Z',
      value: 24.5,
      unit: '°C',
    });
  });

  it('shows selected-asset provenance, freshness, command readiness, and adapter receipt in the properties dock', async () => {
    mockUseCurrentUser.mockReturnValue({
      user: { role: 'operator', permissions: ['devices.control', 'devices.manage', 'audit.read'] },
      token: 'scene-test-token',
    });
    const updatedAt = new Date().toISOString();
    sceneTwinDevices = initialDevices.map((device) => device.id === 11
      ? {
        ...device,
        last_updated: updatedAt,
        state: {
          last_command_delivery: {
            accepted: true,
            confirmed: false,
            message: 'Controller accepted the request.',
            acknowledged_at: updatedAt,
          },
        },
      }
      : device);
    render(<ScenePage />);

    await screen.findByTestId('estate-scene');
    fireEvent.click(screen.getByRole('button', { name: 'Select simulated rover' }));
    const operations = screen.getByRole('region', { name: 'Selected asset operations' });

    expect(within(operations).getByText('simulated')).toBeInTheDocument();
    expect(within(operations).getByText('Fresh · <1m')).toBeInTheDocument();
    expect(within(operations).getByText('Accepted; confirmation pending')).toBeInTheDocument();
    expect(within(operations).getByText('Controller accepted the request.')).toBeInTheDocument();
    await waitFor(() => expect(within(operations).getByRole('button', { name: 'start' })).toBeEnabled());
    expect(within(operations).getByRole('link', { name: /View command and interlock history/ })).toHaveAttribute('href', '#scene-command-history');
  });

  it('keeps command controls disabled for users without device-control authority', async () => {
    mockUseCurrentUser.mockReturnValue({
      user: { role: 'viewer', permissions: [] },
      token: 'scene-test-token',
    });
    const updatedAt = new Date().toISOString();
    sceneTwinDevices = initialDevices.map((device) => device.id === 11
      ? { ...device, last_updated: updatedAt }
      : device);
    render(<ScenePage />);

    await screen.findByTestId('estate-scene');
    fireEvent.click(screen.getByRole('button', { name: 'Select simulated rover' }));
    const operations = screen.getByRole('region', { name: 'Selected asset operations' });

    expect(within(operations).getByText('Device control permission is required.')).toBeInTheDocument();
    expect(within(operations).getByRole('button', { name: 'start' })).toBeDisabled();
  });

  it('saves numpad orbit orientation with scene bookmarks', async () => {
    render(<ScenePage />);

    await screen.findByTestId('estate-scene');
    fireEvent.keyDown(window, { key: '6', code: 'Numpad6' });
    fireEvent.keyDown(window, { key: '8', code: 'Numpad8' });
    fireEvent.click(screen.getByText('Site setup, saved views, and accessibility settings'));
    fireEvent.change(screen.getByPlaceholderText('Name this view'), { target: { value: 'Orbit view' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save view' }));

    await waitFor(() => {
      expect(mockFetch).toHaveBeenCalledWith(
        expect.stringMatching(/\/api\/v1\/scene\/bookmarks$/),
        expect.objectContaining({ method: 'POST' }),
      );
    });
    const saveCall = mockFetch.mock.calls.find(([url, options]) => (
      url.endsWith('/api/v1/scene/bookmarks') && options.method === 'POST'
    ));
    expect(JSON.parse(saveCall[1].body).view_state.camera_orbit).toEqual({
      azimuth: Math.PI / 12,
      elevation: Math.PI / 12,
    });
  });

  it('searches and selects objects from the editor outliner and supports transform shortcuts', async () => {
    render(<ScenePage />);

    await screen.findByTestId('estate-scene');
    expect(screen.getByRole('link', { name: 'Skip to 3D scene editor' }))
      .toHaveAttribute('href', '#scene-editor-main');
    expect(document.querySelector('#scene-editor-main'))
      .toHaveAttribute('aria-labelledby', 'scene-editor-title');
    const workspacePanels = within(screen.getByRole('group', { name: 'Scene workspace panels' }));
    expect(workspacePanels.getByRole('button', { name: 'Viewport' })).toHaveAttribute('aria-pressed', 'true');
    expect(workspacePanels.getByRole('button', { name: 'Viewport' })).toHaveAttribute('aria-controls', 'scene-viewport-panel');
    expect(workspacePanels.getByRole('button', { name: 'Outliner' }))
      .toHaveAttribute('aria-controls', 'scene-outliner-panel');
    expect(workspacePanels.getByRole('button', { name: 'Properties' }))
      .toHaveAttribute('aria-controls', 'scene-properties');
    fireEvent.click(workspacePanels.getByRole('button', { name: 'Outliner' }));
    expect(workspacePanels.getByRole('button', { name: 'Outliner' })).toHaveAttribute('aria-pressed', 'true');
    fireEvent.change(screen.getByLabelText('Search scene objects'), { target: { value: 'rover-11' } });
    fireEvent.click(screen.getByRole('button', { name: 'Select Simulated rover robot' }));
    expect(await screen.findByRole('heading', { name: 'Simulated rover' })).toBeInTheDocument();
    expect(workspacePanels.getByRole('button', { name: 'Properties' })).toHaveAttribute('aria-pressed', 'true');
    expect(workspacePanels.getByRole('button', { name: 'Properties' })).toHaveFocus();

    fireEvent.click(screen.getByRole('button', { name: 'Edit scene' }));
    fireEvent.keyDown(screen.getByLabelText('Search scene objects'), { key: 'e' });
    expect(mockSceneProps.transformMode).toBe('select');
    fireEvent.keyDown(window, { key: 'w' });
    expect(mockSceneProps.transformMode).toBe('translate');

    fireEvent.click(screen.getByRole('button', { name: 'Edit properties' }));
    expect(screen.getByLabelText('Asset kind')).toBeInTheDocument();
  });

  it('keeps unsaved property edits in the dock and guards selection changes', async () => {
    const confirm = jest.spyOn(window, 'confirm').mockReturnValue(false);
    render(<ScenePage />);

    await screen.findByTestId('estate-scene');
    fireEvent.click(screen.getByRole('button', { name: 'Edit scene' }));
    fireEvent.click(screen.getByRole('button', { name: 'Select simulated rover' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Edit asset' }));
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Draft rover name' } });

    expect(screen.getByText('Unsaved property changes.')).toBeInTheDocument();
    const sensorObject = screen.getByRole('button', { name: 'Select Simulated sensor sensor' });
    fireEvent.click(sensorObject);
    expect(confirm).toHaveBeenCalledWith('Discard unsaved property changes and select another object?');
    expect(sensorObject).toHaveAttribute('aria-pressed', 'false');
    expect(screen.getByLabelText('Name')).toHaveValue('Draft rover name');

    confirm.mockReturnValue(true);
    fireEvent.click(sensorObject);
    expect(await screen.findByRole('heading', { name: 'Simulated sensor' })).toBeInTheDocument();
    expect(screen.queryByText('Unsaved property changes.')).not.toBeInTheDocument();
  });

  it('preserves the docked property draft and blocks resave after a revision conflict', async () => {
    failPropertyUpdateConflict = true;
    render(<ScenePage />);

    await screen.findByTestId('estate-scene');
    fireEvent.click(screen.getByRole('button', { name: 'Edit scene' }));
    fireEvent.click(screen.getByRole('button', { name: 'Select simulated rover' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Edit asset' }));
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Draft rover name' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'This record changed on the server. Your draft is preserved; cancel and reload the scene before trying again.',
    );
    expect(screen.getByLabelText('Name')).toHaveValue('Draft rover name');
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled();
  });

  it('lets an administrator change asset kind and zone and resets stale placement', async () => {
    render(<ScenePage />);

    await screen.findByTestId('estate-scene');
    fireEvent.click(screen.getByRole('button', { name: 'Edit scene' }));
    fireEvent.click(screen.getByRole('button', { name: 'Select simulated rover' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Edit asset' }));
    fireEvent.change(screen.getByLabelText('Asset kind'), { target: { value: 'sensor' } });
    fireEvent.change(screen.getByLabelText('Zone / location'), { target: { value: '10' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));

    await screen.findByText('Selected record updated.');
    const updateCall = mockFetch.mock.calls.find(([url, options]) => (
      url.endsWith('/digital-twin/devices/11') && options.method === 'PUT'
    ));
    expect(JSON.parse(updateCall[1].body)).toMatchObject({
      kind: 'sensor',
      zone_id: 10,
      position_configured: false,
    });
  });

  it('keeps unsaved transforms when edit-mode exit is cancelled', async () => {
    const confirm = jest.spyOn(window, 'confirm').mockReturnValue(false);
    render(<ScenePage />);

    await screen.findByTestId('estate-scene');
    fireEvent.click(screen.getByRole('button', { name: 'Edit scene' }));
    fireEvent.click(screen.getByRole('button', { name: 'Stage simulated move' }));
    expect(await screen.findByRole('button', { name: 'Save edits (1)' })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Exit edit mode' }));

    expect(confirm).toHaveBeenCalledWith('Discard unsaved scene changes and leave edit mode?');
    expect(screen.getByRole('button', { name: 'Save edits (1)' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Exit edit mode' })).toBeInTheDocument();
  });

  it('saves a staged transform with its persisted revision and reports success', async () => {
    render(<ScenePage />);

    await screen.findByTestId('estate-scene');
    fireEvent.click(screen.getByRole('button', { name: 'Edit scene' }));
    fireEvent.click(screen.getByRole('button', { name: 'Stage simulated move' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Save edits (1)' }));

    expect(await screen.findByText('1 scene edit(s) saved.')).toBeInTheDocument();
    const updateCall = mockFetch.mock.calls.find(([url, options]) => (
      url.endsWith('/digital-twin/devices/11') && options.method === 'PUT'
    ));
    expect(JSON.parse(updateCall[1].body)).toMatchObject({
      position: [2, 0, 3],
      orientation: { x: 0, y: 90, z: 0 },
      expected_last_updated: '2026-11-13T00:00:00Z',
    });
  });

  it('surfaces an unavailable twin response instead of showing a successful load', async () => {
    jest.spyOn(console, 'error').mockImplementation(() => {});
    failDeviceLoad = true;
    render(<ScenePage />);

    await waitFor(() => {
      expect(screen.getByText(/Live refresh failed; showing the last successful scene/)).toBeInTheDocument();
    });
    expect(screen.getByText(/Unable to load the tenant digital twin/)).toBeInTheDocument();
  });
});
