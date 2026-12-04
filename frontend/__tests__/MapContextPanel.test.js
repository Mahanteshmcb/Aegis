import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import MapContextPanel, {
  geospatialToLocal,
  getOamImageryTileUrl,
  getOamSearchUrl,
  isReusableOpenImageryLicense,
  localToGeospatial,
} from '../components/3d/MapContextPanel';

jest.mock('maplibre-gl', () => {
  class MockMarker {
    constructor() { this.element = null; }
    setLngLat() { return this; }
    setPopup() { return this; }
    addTo() { return this; }
    remove() {}
  }
  class MockPopup {
    setText() { return this; }
  }
  class MockMap {
    constructor() {
      this.layers = new Set();
      this.sources = new Set();
      this.visibilityChanges = [];
      MockMap.instances.push(this);
    }
    addControl() {}
    once(event, callback) { if (event === 'load') callback(); }
    on() {}
    getSource(id) { return id === 'openmaptiles' || this.sources.has(id) ? {} : null; }
    getLayer(id) { return this.layers.has(id) ? {} : null; }
    addLayer(layer) { this.layers.add(layer.id); }
    addSource(id) { this.sources.add(id); }
    removeLayer(id) { this.layers.delete(id); }
    removeSource(id) { this.sources.delete(id); }
    setLayoutProperty(layerId, property, value) { this.visibilityChanges.push([layerId, property, value]); }
    getBounds() {
      return {
        getWest: () => 77.57,
        getSouth: () => 12.95,
        getEast: () => 77.62,
        getNorth: () => 12.99,
      };
    }
    remove() {}
  }
  MockMap.instances = [];
  return {
    Map: MockMap,
    Marker: MockMarker,
    NavigationControl: class {},
    AttributionControl: class {},
    Popup: MockPopup,
  };
}, { virtual: true });

describe('MapContextPanel', () => {
  const originalFetch = global.fetch;
  afterEach(() => {
    jest.restoreAllMocks();
    if (originalFetch === undefined) delete global.fetch;
    else global.fetch = originalFetch;
  });

  it('round-trips local coordinates through the coordinate reference origin', () => {
    const reference = {
      origin: { latitude: 12.9716, longitude: 77.5946, elevation_m: 920 },
    };
    const local = { x: 100, y: 5, z: -50 };
    const geospatial = localToGeospatial(reference, local);
    const restored = geospatialToLocal(reference, geospatial);
    expect(restored.x).toBeCloseTo(100, 6);
    expect(restored.y).toBe(5);
    expect(restored.z).toBeCloseTo(-50, 6);
  });

  it('shows an explicit missing-origin fallback', () => {
    render(<MapContextPanel reference={null} nodes={[]} />);
    expect(screen.getByRole('alert')).toHaveTextContent('Set a coordinate reference origin');
  });

  it('builds bounded OpenAerialMap STAC and raster requests', () => {
    const bbox = [77.57, 12.95, 77.62, 12.99];
    const searchUrl = new URL(getOamSearchUrl(bbox, ['openaerialmap']));
    expect(searchUrl.searchParams.get('bbox')).toBe(bbox.join(','));
    expect(searchUrl.searchParams.get('collections')).toBe('openaerialmap');
    expect(searchUrl.searchParams.get('limit')).toBe('50');

    expect(getOamImageryTileUrl({
      collection: 'openaerialmap',
      id: 'aerial-item-1',
      assets: { visual: { type: 'image/tiff' } },
    })).toContain('/collections/openaerialmap/items/aerial-item-1/tiles/WebMercatorQuad/{z}/{x}/{y}?assets=visual');
    expect(getOamImageryTileUrl({ collection: 'cop-dem-glo-30', id: 'dem-1', assets: { data: {} } })).toBeNull();
  });

  it('only enables imagery with explicit reusable licenses', () => {
    expect(isReusableOpenImageryLicense('CC-BY-4.0')).toBe(true);
    expect(isReusableOpenImageryLicense('CC-BY-SA-4.0')).toBe(true);
    expect(isReusableOpenImageryLicense('CC-BY-NC-4.0')).toBe(false);
    expect(isReusableOpenImageryLicense('other')).toBe(false);
    expect(isReusableOpenImageryLicense('')).toBe(false);
  });

  it('provides an open 3D footprint map and toggles buildings without recreating the map', async () => {
    render(<MapContextPanel
      reference={{ origin: { latitude: 12.9716, longitude: 77.5946 } }}
      nodes={[]}
    />);

    expect(await screen.findByRole('button', { name: 'Find open aerial imagery for this area' })).toBeEnabled();
    const buildingsToggle = screen.getByLabelText('3D building footprints');
    expect(buildingsToggle).toBeEnabled();
    expect(screen.getByText(/not measured building geometry/i)).toBeInTheDocument();

    const maps = jest.requireMock('maplibre-gl').Map.instances;
    expect(maps).toHaveLength(1);
    fireEvent.click(buildingsToggle);
    await waitFor(() => expect(buildingsToggle).not.toBeChecked());
    expect(maps).toHaveLength(1);
    expect(maps[0].visibilityChanges).toContainEqual(['aegis-open-buildings-3d', 'visibility', 'none']);
  });

  it('searches imagery only on request and blocks overlays without a reusable license', async () => {
    const fetchSpy = jest.fn()
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          collections: [
            {
              id: 'licensed',
              title: 'Open imagery collection',
              license: 'CC-BY-4.0',
              renders: { visual: {} },
              providers: [{ name: 'Local mapping team' }],
            },
            {
              id: 'restricted',
              title: 'Restricted collection',
              license: 'CC-BY-NC-4.0',
              renders: { visual: {} },
            },
          ],
        }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          features: [
            {
              collection: 'licensed',
              id: 'photo-1',
              assets: { visual: {} },
              properties: { title: 'Licensed aerial photo', datetime: '2025-01-02T00:00:00Z' },
            },
            {
              collection: 'restricted',
              id: 'photo-2',
              assets: { visual: {} },
              properties: { title: 'Restricted aerial photo' },
            },
          ],
        }),
      });
    global.fetch = fetchSpy;

    render(<MapContextPanel
      reference={{ origin: { latitude: 12.9716, longitude: 77.5946 } }}
      nodes={[]}
    />);
    const searchButton = await screen.findByRole('button', { name: 'Find open aerial imagery for this area' });
    expect(fetchSpy).not.toHaveBeenCalled();

    fireEvent.click(searchButton);
    const licensedImageButton = await screen.findByRole('button', { name: 'Show aerial image Licensed aerial photo' });
    const restrictedImageButton = screen.getByRole('button', { name: 'Show aerial image Restricted aerial photo' });
    expect(licensedImageButton).toBeEnabled();
    expect(restrictedImageButton).toBeDisabled();
    expect(screen.getByText(/Local mapping team · CC-BY-4.0/)).toBeInTheDocument();
    expect(fetchSpy).toHaveBeenCalledTimes(2);
    expect(fetchSpy.mock.calls[1][0]).toContain('/search?');
    expect(fetchSpy.mock.calls[1][0]).toContain('bbox=');

    fireEvent.click(licensedImageButton);
    await waitFor(() => expect(licensedImageButton).toHaveTextContent('Showing'));
    const maps = jest.requireMock('maplibre-gl').Map.instances;
    expect(maps[maps.length - 1].sources.has('aegis-open-aerial-source')).toBe(true);
  });
});
