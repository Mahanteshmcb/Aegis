import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  AttributionControl,
  Map as MapLibreMap,
  Marker,
  NavigationControl,
  Popup,
} from 'maplibre-gl';

const EARTH_RADIUS_M = 6378137;
const OPENFREEMAP_STYLE_URL = 'https://tiles.openfreemap.org/styles/liberty';
const OPENFREEMAP_ATTRIBUTION = 'OpenFreeMap · © OpenMapTiles · © OpenStreetMap contributors';
const OAM_STAC_URL = 'https://api.imagery.hotosm.org/stac';
const OAM_RASTER_URL = 'https://tiles.imagery.hotosm.org/raster';
const BUILDING_LAYER_ID = 'aegis-open-buildings-3d';
const IMAGERY_LAYER_ID = 'aegis-open-aerial-imagery';
const IMAGERY_SOURCE_ID = 'aegis-open-aerial-source';

export const getOamSearchUrl = (bbox, collectionIds = []) => {
  const params = new URLSearchParams({
    bbox: bbox.join(','),
    limit: '50',
    sortby: '-datetime',
  });
  if (collectionIds.length) params.set('collections', collectionIds.join(','));
  return `${OAM_STAC_URL}/search?${params.toString()}`;
};

export const getOamImageryTileUrl = (item) => {
  const collectionId = item?.collection;
  const itemId = item?.id;
  const assetName = item?.assets?.visual ? 'visual' : '';
  if (!collectionId || !itemId || !assetName) return null;
  return `${OAM_RASTER_URL}/collections/${encodeURIComponent(collectionId)}/items/${encodeURIComponent(itemId)}/tiles/WebMercatorQuad/{z}/{x}/{y}?assets=${assetName}`;
};

export const isReusableOpenImageryLicense = (license) => {
  const normalized = String(license || '').toUpperCase();
  return normalized === 'CC0'
    || normalized.startsWith('CC0-')
    || /^CC-BY-(1\.0|2\.0|2\.5|3\.0|4\.0)$/.test(normalized)
    || /^CC-BY-SA-(1\.0|2\.0|2\.5|3\.0|4\.0)$/.test(normalized)
    || normalized === 'ODBL-1.0'
    || normalized === 'PDDL-1.0';
};

export const localToGeospatial = (reference, point) => {
  const origin = reference?.origin;
  if (!origin || !Number.isFinite(Number(origin.latitude)) || !Number.isFinite(Number(origin.longitude))) return null;
  const x = Number(point?.x);
  const y = Number(point?.y);
  const z = Number(point?.z);
  if (![x, y, z].every(Number.isFinite)) return null;
  const originLatitude = Number(origin.latitude);
  const latitude = originLatitude + (z / EARTH_RADIUS_M) * (180 / Math.PI);
  const longitude = Number(origin.longitude)
    + (x / (EARTH_RADIUS_M * Math.cos(originLatitude * Math.PI / 180))) * (180 / Math.PI);
  return {
    latitude,
    longitude,
    elevation_m: Number(origin.elevation_m || 0) + y,
  };
};

export const geospatialToLocal = (reference, point) => {
  const origin = reference?.origin;
  if (!origin || ![point?.latitude, point?.longitude].every((value) => Number.isFinite(Number(value)))) return null;
  const originLatitude = Number(origin.latitude);
  return {
    x: EARTH_RADIUS_M * ((Number(point.longitude) - Number(origin.longitude)) * Math.PI / 180)
      * Math.cos(originLatitude * Math.PI / 180),
    y: Number(point.elevation_m ?? origin.elevation_m ?? 0) - Number(origin.elevation_m || 0),
    z: EARTH_RADIUS_M * ((Number(point.latitude) - originLatitude) * Math.PI / 180),
  };
};

export default function MapContextPanel({ reference, nodes = [], selectedNodeId = null, onNodeSelect }) {
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const markersRef = useRef([]);
  const imageryAbortRef = useRef(null);
  const [mapError, setMapError] = useState('');
  const [mapState, setMapState] = useState('loading');
  const [buildingLayerAvailable, setBuildingLayerAvailable] = useState(false);
  const [buildingsVisible, setBuildingsVisible] = useState(true);
  const [imageryItems, setImageryItems] = useState([]);
  const [imageryLoading, setImageryLoading] = useState(false);
  const [imageryMessage, setImageryMessage] = useState('');
  const [selectedImageryId, setSelectedImageryId] = useState('');
  const buildingsVisibleRef = useRef(buildingsVisible);
  buildingsVisibleRef.current = buildingsVisible;
  const origin = reference?.origin;
  const originLatitude = Number(origin?.latitude);
  const originLongitude = Number(origin?.longitude);

  const markers = useMemo(() => nodes.map((node) => {
    const point = localToGeospatial(reference, {
      x: Number(node.position?.x || 0),
      y: Number(node.position?.y || 0),
      z: Number(node.position?.z || 0),
    });
    return point ? { node, point } : null;
  }).filter(Boolean), [nodes, reference]);

  useEffect(() => {
    imageryAbortRef.current?.abort();
    imageryAbortRef.current = null;
    setImageryLoading(false);
    setImageryMessage('');
    setImageryItems([]);
    setSelectedImageryId('');
    setMapError('');
    if (!containerRef.current || !origin || !Number.isFinite(originLatitude) || !Number.isFinite(originLongitude)) {
      setMapState('missing');
      setMapError('Set a coordinate reference origin to show this estate on the map.');
      return undefined;
    }
    setMapState('loading');

    let map;
    try {
      const styleUrl = process.env.NEXT_PUBLIC_MAP_STYLE_URL;
      const mapStyle = styleUrl
        ? styleUrl
        : OPENFREEMAP_STYLE_URL;
      map = new MapLibreMap({
        container: containerRef.current,
        style: mapStyle,
        center: [originLongitude, originLatitude],
        zoom: 16,
        pitch: 48,
        maxPitch: 70,
        attributionControl: true,
      });
      mapRef.current = map;
      map.addControl(new NavigationControl({ showCompass: true }), 'top-right');
      map.addControl(new AttributionControl({
        customAttribution: OPENFREEMAP_ATTRIBUTION,
      }), 'bottom-right');
      map.once('load', () => {
        const hasVectorBuildings = Boolean(map.getSource('openmaptiles'));
        if (hasVectorBuildings && !map.getLayer(BUILDING_LAYER_ID)) {
          map.addLayer({
            id: BUILDING_LAYER_ID,
            type: 'fill-extrusion',
            source: 'openmaptiles',
            'source-layer': 'building',
            minzoom: 14,
            filter: ['==', ['geometry-type'], 'Polygon'],
            paint: {
              'fill-extrusion-color': '#9ca3af',
              'fill-extrusion-height': [
                'to-number',
                ['get', 'render_height'],
                ['to-number', ['get', 'height'], 3],
              ],
              'fill-extrusion-base': [
                'to-number',
                ['get', 'render_min_height'],
                ['to-number', ['get', 'min_height'], 0],
              ],
              'fill-extrusion-opacity': 0.82,
            },
          });
        }
        setBuildingLayerAvailable(hasVectorBuildings);
        if (hasVectorBuildings) {
          map.setLayoutProperty(BUILDING_LAYER_ID, 'visibility', buildingsVisibleRef.current ? 'visible' : 'none');
        }
        setMapError('');
        setMapState('ready');
      });
      map.on('error', (event) => {
        if (event?.sourceId === IMAGERY_SOURCE_ID) {
          setImageryMessage('The selected aerial imagery tiles are unavailable.');
          return;
        }
        setMapState('error');
        setMapError('Map tiles are unavailable. The site-local 3D editor remains usable.');
      });
    } catch {
      setMapState('error');
      setMapError('Map provider is unavailable. The site-local 3D editor remains usable.');
    }
    return () => {
      imageryAbortRef.current?.abort();
      imageryAbortRef.current = null;
      markersRef.current.forEach((marker) => marker.remove());
      markersRef.current = [];
      if (map?.getLayer(IMAGERY_LAYER_ID)) map.removeLayer(IMAGERY_LAYER_ID);
      if (map?.getSource(IMAGERY_SOURCE_ID)) map.removeSource(IMAGERY_SOURCE_ID);
      map?.remove();
      mapRef.current = null;
    };
  }, [origin, originLatitude, originLongitude]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !buildingLayerAvailable || !map.getLayer(BUILDING_LAYER_ID)) return;
    map.setLayoutProperty(BUILDING_LAYER_ID, 'visibility', buildingsVisible ? 'visible' : 'none');
  }, [buildingLayerAvailable, buildingsVisible]);

  async function searchOpenImagery() {
    const map = mapRef.current;
    if (!map || mapState !== 'ready') return;
    const bounds = map.getBounds();
    const bbox = [bounds.getWest(), bounds.getSouth(), bounds.getEast(), bounds.getNorth()];
    imageryAbortRef.current?.abort();
    const controller = new AbortController();
    imageryAbortRef.current = controller;
    setImageryLoading(true);
    setImageryMessage('');
    setImageryItems([]);
    setSelectedImageryId('');
    try {
      const collectionsResponse = await fetch(`${OAM_STAC_URL}/collections?bbox=${encodeURIComponent(bbox.join(','))}&limit=100`, {
        signal: controller.signal,
      });
      if (!collectionsResponse.ok) throw new Error('OpenAerialMap catalog is unavailable.');
      const collectionsResult = await collectionsResponse.json();
      if (!Array.isArray(collectionsResult?.collections)) throw new Error('OpenAerialMap returned an invalid collections response.');
      const collections = collectionsResult.collections;
      const imageCollections = collections.filter((collection) => (
        collection.renders?.visual || collection.item_assets?.visual
      ));
      if (!imageCollections.length) {
        setImageryMessage('No open aerial imagery collections cover this map area.');
        return;
      }

      const response = await fetch(getOamSearchUrl(bbox, imageCollections.map((collection) => collection.id)), {
        signal: controller.signal,
      });
      if (!response.ok) throw new Error('Unable to search the OpenAerialMap catalog.');
      const result = await response.json();
      if (!Array.isArray(result?.features)) throw new Error('OpenAerialMap returned an invalid imagery response.');
      const collectionById = new Map(imageCollections.map((collection) => [collection.id, collection]));
      const items = result.features
        .filter((item) => item?.assets?.visual && item.collection)
        .map((item) => ({
          ...item,
          collection_title: collectionById.get(item.collection)?.title || item.collection,
          collection_license: collectionById.get(item.collection)?.license || item.properties?.license || '',
          collection_attribution: [
            ...(collectionById.get(item.collection)?.providers || []),
            ...(item.properties?.providers || []),
          ].map((provider) => (typeof provider === 'string' ? provider : provider.name))
            .filter(Boolean)
            .filter((name, index, names) => names.indexOf(name) === index)
            .join(', '),
        }));
      setImageryItems(items);
      setImageryMessage(items.length
        ? `${items.length} open imagery result(s) found. Check each license before use.`
        : 'No aerial imagery is cataloged for this area; building footprints are map data, not imagery.');
    } catch (error) {
      if (!(error instanceof Error && error.name === 'AbortError')) {
        setImageryMessage(error instanceof Error ? error.message : 'Unable to search open aerial imagery.');
      }
    } finally {
      if (imageryAbortRef.current === controller) {
        imageryAbortRef.current = null;
        setImageryLoading(false);
      }
    }
  }

  function applyOpenImagery(item) {
    const map = mapRef.current;
    const tileUrl = getOamImageryTileUrl(item);
    if (!map || !tileUrl) {
      setImageryMessage('This catalog item has no compatible visual raster asset.');
      return;
    }
    if (!isReusableOpenImageryLicense(item.collection_license)) {
      setImageryMessage(`Imagery license "${item.collection_license || 'unknown'}" is not approved for use here.`);
      return;
    }
    if (map.getLayer(IMAGERY_LAYER_ID)) map.removeLayer(IMAGERY_LAYER_ID);
    if (map.getSource(IMAGERY_SOURCE_ID)) map.removeSource(IMAGERY_SOURCE_ID);
    const source = {
      type: 'raster',
      tiles: [tileUrl],
      tileSize: 256,
      minzoom: 0,
      maxzoom: 22,
    };
    if (Array.isArray(item.bbox) && item.bbox.length === 4) source.bounds = item.bbox;
    map.addSource(IMAGERY_SOURCE_ID, source);
    map.addLayer({
      id: IMAGERY_LAYER_ID,
      type: 'raster',
      source: IMAGERY_SOURCE_ID,
      paint: { 'raster-opacity': 0.96 },
    }, buildingLayerAvailable ? BUILDING_LAYER_ID : undefined);
    setSelectedImageryId(item.id);
    setImageryMessage('');
  }

  function clearOpenImagery() {
    const map = mapRef.current;
    if (map?.getLayer(IMAGERY_LAYER_ID)) map.removeLayer(IMAGERY_LAYER_ID);
    if (map?.getSource(IMAGERY_SOURCE_ID)) map.removeSource(IMAGERY_SOURCE_ID);
    setSelectedImageryId('');
  }

  useEffect(() => {
    const map = mapRef.current;
    if (!map || mapState !== 'ready') return;
    markersRef.current.forEach((marker) => marker.remove());
    markersRef.current = markers.map(({ node, point }) => {
      const element = document.createElement('button');
      element.type = 'button';
      element.className = 'h-5 w-5 rounded-full border-2 border-white bg-cyan-500 shadow';
      element.setAttribute('aria-label', `Focus ${node.name}`);
      element.title = node.name;
      element.onclick = () => onNodeSelect?.(node);
      return new Marker({ element })
        .setLngLat([point.longitude, point.latitude])
        .setPopup(new Popup({ offset: 10 }).setText(`${node.name} · inferred/imported context`))
        .addTo(map);
    });
  }, [markers, mapState, onNodeSelect]);

  return (
    <section aria-label="Open map geographic context" className="space-y-2 rounded border border-slate-800 bg-slate-950 p-3">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold text-cyan-200">Geographic context · open data</h3>
          <p className="text-[10px] text-slate-500">3D OSM footprints and contributed imagery are context, not surveyed building models.</p>
        </div>
        <span className="text-[10px] uppercase text-slate-500">{mapState}</span>
      </div>
      {mapError && <p role="alert" className="rounded border border-amber-800 px-2 py-1 text-xs text-amber-200">{mapError}</p>}
      <div ref={containerRef} className="h-80 w-full overflow-hidden rounded border border-slate-800 bg-slate-900 md:h-136" />
      <div className="flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-2 text-xs text-slate-300">
          <input
            type="checkbox"
            checked={buildingsVisible}
            disabled={!buildingLayerAvailable}
            onChange={(event) => setBuildingsVisible(event.target.checked)}
          />
          3D building footprints
        </label>
        <button
          type="button"
          onClick={searchOpenImagery}
          disabled={mapState !== 'ready' || imageryLoading}
          className="rounded border border-cyan-800 px-3 py-2 text-xs text-cyan-100 hover:bg-cyan-950 disabled:opacity-50"
        >{imageryLoading ? 'Searching imagery…' : 'Find open aerial imagery for this area'}</button>
        {selectedImageryId && <button
          type="button"
          onClick={clearOpenImagery}
          className="rounded border border-slate-700 px-3 py-2 text-xs text-slate-300 hover:bg-slate-900"
        >Clear aerial layer</button>}
      </div>
      <p className="text-[10px] text-slate-500">
        Building height comes from OpenStreetMap attributes when available and a 3 m display fallback otherwise. It is not measured building geometry.
      </p>
      {imageryMessage && <p role="status" className="rounded border border-slate-800 px-2 py-1 text-xs text-slate-300">{imageryMessage}</p>}
      {imageryItems.length > 0 && <ul aria-label="Open aerial imagery results" className="grid gap-2 md:grid-cols-2">
        {imageryItems.map((item) => {
          const license = item.collection_license;
          const licenseAllowed = isReusableOpenImageryLicense(license);
          const title = item.properties?.title || item.id;
          const capturedAt = item.properties?.datetime || item.properties?.start_datetime;
          const capturedDate = capturedAt && !Number.isNaN(Date.parse(capturedAt))
            ? new Date(capturedAt).toLocaleDateString()
            : '';
          return (
            <li key={`${item.collection}:${item.id}`} className="flex items-start justify-between gap-3 rounded border border-slate-800 bg-slate-950/60 p-2">
              <div className="min-w-0">
                <p className="truncate text-xs font-medium text-slate-100">{title}</p>
                <p className="mt-1 text-[10px] text-slate-500">
                  {item.collection_title} · {item.collection_attribution || 'source attribution not supplied'} · {license || 'license unspecified'}
                  {capturedDate ? ` · ${capturedDate}` : ''}
                </p>
              </div>
              <button
                type="button"
                aria-label={`Show aerial image ${title}`}
                disabled={!licenseAllowed}
                onClick={() => applyOpenImagery(item)}
                className="shrink-0 rounded border border-cyan-900 px-2 py-1.5 text-[10px] text-cyan-100 disabled:cursor-not-allowed disabled:opacity-40"
                title={licenseAllowed ? 'Overlay this licensed image on the map' : 'Only explicitly reusable licenses can be overlaid'}
              >{selectedImageryId === item.id ? 'Showing' : 'Show image'}</button>
            </li>
          );
        })}
      </ul>}
      {reference?.provenance && <p className="text-[10px] text-slate-500">Coordinate provenance: {reference.provenance}</p>}
    </section>
  );
}
