# Phase 6 Scene Contract Inventory

**Status:** implementation inventory for Phase 6A-6F. Phase 6C software work is
complete; external browser, physical-device, exact survey, and exact-model
acceptance remains open where applicable.

## Renderer

- Primary 3D renderer: React Three Fiber with Three.js and Drei.
- Main scene: `frontend/components/3d/EstateScene.js`.
- Scene page integration: `frontend/pages/3d-scene.js`.
- Model loading: `useGLTF`/`GLTFLoader` support for glTF 2.0 and GLB assets.
- Bundled models are illustrative unless separately validated and licensed.
- Procedural geometry is the required fallback for unavailable or unsupported models.

## Coordinate convention

- Scene coordinates use Three.js convention: right-handed axes with Y upward.
- Estate hierarchy coordinates are stored as JSON objects `{ x, y, z }`.
- Current estate hierarchy dimensions use `{ x, y, z }` with meters as the default unit.
- Device and operational positions use existing site-level coordinate fields where available; they must remain separate from customer blueprint geometry.
- Layout node metadata currently records `spatial_status`, `coordinate_system`, `length_unit`, and `orientation`.
- Validated statuses: `inferred`, `surveyed`, and `imported` at the estate-node API boundary.
- Unknown coordinates must not be converted into a false surveyed value.

## Scene data boundaries

### Customer layout blueprint

- Estates: `Estate` rows owned by a tenant.
- Hierarchy nodes: `EstateNode` rows for zones, buildings, rooms, and sections.
- Canonical APIs: `/api/v1/estate-layout`.
- Persisted fields: tenant, estate, parent, node type, name, description, position, dimensions, and metadata.
- Mutations require `zones.manage` and tenant ownership.
- Layout edits must not mutate operational device configuration or emit control commands.
- An existing estate can be cloned with `POST /api/v1/estate-layout/{estate_id}/clone`.
- Clones receive a new estate ID, copied layout metadata, and remapped node parent IDs.
- Source and cloned estates remain independent; edits to one do not mutate the other.

### Legacy scene entities

- Database model: `SceneEntity`.
- API: `/api/v1/scene/entities`.
- Fields: name, type, model, x, y, z, rotation, and arbitrary state.
- This surface is not the canonical customer hierarchy contract and must not be expanded with operational state duplication.

### Scene view bookmarks

- Database model: `SceneViewBookmark`.
- API: `/api/v1/scene/bookmarks`.
- Persisted view state includes camera preset, zoom, interaction mode, label density, layers, and filters.
- Bookmarks are tenant/user scoped and do not define asset placement or coordinate truth.

## Supported model formats

- Preferred runtime format: GLB where a compact binary package is appropriate.
- Supported source format: glTF 2.0, including external textures and buffers.
- Realistic architecture sample: `modular_factory_facade.gltf` with a local asset license record.
- The versioned scene catalog exposes this Poly Haven CC0 model as
  `modular-factory-facade`, validates its glTF 2.0 JSON and local buffer/texture
  references, and records source/license links on an instantiated building
  node. This is a reusable industrial facade model, not an exact customer
  building or survey result.
- The same catalog exposes four Kenney Nature Kit 2.1 landscape models (oak,
  pine, bush, and rock), validates their bundled GLBs under the encoded
  `GLTF format` directory, and supports static landscape instances without a
  device twin. Its local `License.txt` records CC0; these stylized models are
  not survey or species-verified site features.
- The `/3d-scene` catalog uses one on-demand, bounded 3D preview canvas for the
  selected reviewed model, avoiding a separate continuously rendered WebGL
  context for every catalog card. Preview model URLs are an explicit frontend
  allowlist; model load failures show an unavailable-preview fallback.
- Catalog source and license citations are shown as external links only when
  their URLs use HTTPS, with `noopener noreferrer` on new tabs.
- In the estate renderer, the reviewed factory and Kenney landscape models are
  normalized to the node's saved dimensions and bottom-center origin, so layout
  resizing remains visible after a node is reloaded.
- `useGLTF` loads URL-based assets and the UI must retain a procedural fallback.
- Additional formats, uploads, and server-side conversion require a separate import specification.

## Reusable blueprints

- Versioned reusable definitions are available through
  `GET /api/v1/estate-layout/blueprints` and
  `GET /api/v1/estate-layout/blueprints/{blueprint_id}`.
- Catalog categories are `building`, `zone`, and `asset`.
- Definitions include node type, default dimensions, meter units, model
  reference metadata, source, capabilities, and expected telemetry names.
- Expected telemetry describes a blueprint capability; it is not live telemetry.
- `POST /api/v1/estate-layout/{estate_id}/blueprints/{blueprint_id}/instantiate`
  creates a tenant-owned, independently editable hierarchy node. It requires
  `zones.manage`, preserves parent/tenant validation, and does not create a
  canonical device or actuator record.
- Instantiated nodes remain planning instances with `live_device: false`,
  inferred spatial status, and a blueprint attachment for auditability.

## Demonstration contract

- `GET /api/v1/estate-layout/demo-contract` returns the versioned software-only
  demonstration scene specification.
- The contract identifies the starter estate, representative camera views,
  critical assets, canonical data sources, target browser/device profile, and
  visual acceptance rules.
- It requires inferred/surveyed/imported, simulation/configuration/unavailable,
  and physically verified states to remain distinct.
- Generic models are placeholders, not representations of exact physical assets.

## Migration compatibility

- Blueprint diff responses identify additions, changes, removals, canonical
  links, orphan risk, and the migration preservation policy.
- Canonical links may use `twin_id`, `canonical_asset_id`,
  `canonical_twin_id`, `device_id`, or `robot_id` estate-node metadata.
- Migration preview never silently rewrites custom geometry. Apply remains
  explicit and permission-gated, and preserves canonical devices, telemetry
  history, audit records, and coordinate provenance.

## Persistence and validation limits

- Estate node updates use `{x, y, z}` vectors and optimistic `expected_updated_at` checks.
- Position and orientation values are finite and bounded on the backend.
- Dimensions must be finite and positive.
- Node hierarchy supports canonical starter types and tenant-authored custom type slugs such as `property`, `greenhouse`, `facility`, or `sensor-mount`.
- Tenant-authored hierarchy nodes may use arbitrary same-estate parent depth; node moves reject missing parents and cycles.
- Custom node types are limited to 64 characters and letters, numbers, hyphens, and underscores.
- Spatial provenance metadata supports surveyed, imported, manual-estimate, simulation-placeholder, and unknown statuses.
- Confidence is validated from 0 to 1. Surveyed and imported provenance require a named source.
- Source date and reviewer are optional audit context; unknown coordinates remain unknown rather than being fabricated.
- Tenant custom categories are stored in estate layout metadata under `custom_categories` through `GET/PUT /api/v1/estate-layout/{estate_id}/categories`.
- Category IDs are stable lowercase slugs; category node types are validated custom hierarchy slugs; metadata is tenant-owned and separate from operational live state.
- Blueprint instances retain their source blueprint ID and version in estate layout metadata.
- Blueprint updates are never automatic: `GET /api/v1/estate-layout/{estate_id}/blueprint-diff/{blueprint_id}` previews additions, changes, and removals.
- `POST /api/v1/estate-layout/{estate_id}/blueprint-apply` requires `zones.manage`, explicit confirmation, and an optional matching instance version; it records the migration audit event without silently rewriting custom geometry.
- Scene entity coordinates remain the legacy x/y/z/rotation format and are not automatically aligned with estate-node metadata.
- Create, update, and delete operations must commit before returning success.

## Scene document contract

Schema `1.0` is exported and imported through tenant-scoped estate-layout routes:

- `GET /api/v1/estate-layout/{estate_id}/scene-document`
- `POST /api/v1/estate-layout/{estate_id}/scene-document/import`

A scene document references, but does not duplicate, canonical operational records:

```json
{
  "schema_version": "1.0",
  "estate_id": 1,
  "coordinate_reference": {
    "frame": "site-local",
    "units": "m",
    "axis_convention": "right-handed-y-up",
    "origin": null,
    "crs": null,
    "provenance": "inferred"
  },
  "instances": [],
  "visibility": {}
}
```

Visual instances use stable `estate-node-*` IDs, preserve parent relationships and transforms, and derive provenance from estate-node metadata. Imports reject unsupported schemas, extra fields, mismatched estates, duplicate or unknown IDs, coordinate mismatches, parent cycles, and non-empty target estates. Canonical zone and device state remains owned by the existing tenant APIs.

## 6B coordinate and GeoJSON contract

- Estate coordinate references use a tenant-scoped `site-local` frame with Y
  upward, meters, a WGS84/EPSG:4326 geospatial CRS, named origin, conversion
  method, accuracy, provenance, source, source date, and reviewer.
- `GET/PUT /api/v1/estate-layout/{estate_id}/coordinate-reference` manages the
  frame, with `zones.manage` required for updates.
- `POST /api/v1/estate-layout/{estate_id}/coordinates/geospatial-to-local`
  and `local-to-geospatial` convert finite bounded points through the recorded
  local tangent-plane equirectangular method.
- `POST /api/v1/estate-layout/{estate_id}/geojson/import` accepts
  EPSG:4326/WGS84 GeoJSON Feature or FeatureCollection documents, including
  Point, Polygon, and MultiPolygon geometry. Imports require explicit
  confirmation and a blank target estate.
- Imported footprints produce estate hierarchy nodes with local bounds,
  elevation-aware Y coordinates where source coordinates contain Z values,
  imported provenance, and source metadata. Unsupported CRS and geometry types
  are rejected rather than silently reprojected.

## 6G open-map context

- The `/3d-scene` layout preview includes a provider-configurable MapLibre GL
  map panel. `NEXT_PUBLIC_MAP_STYLE_URL` selects a hosted, self-hosted, or
  licensed style; otherwise the development fallback uses public OSM raster
  tiles and visible OpenStreetMap attribution.
- Public OSM tiles are not a production or offline provider. Production
  deployments must configure approved tiles, quotas, caching, attribution,
  privacy behavior, and terms through `NEXT_PUBLIC_MAP_STYLE_URL`.
- Map selection creates markers from estate nodes using the estate coordinate
  reference origin and the same equirectangular local-frame conversion as the
  backend. Selecting a marker focuses the corresponding hierarchy node.
- Missing coordinate origins and tile/provider errors remain explicit,
  approximate-context states. They do not disable the site-local 3D editor.

## 6C scene asset catalog

- `GET /api/v1/estate-layout/assets` provides a versioned searchable asset
  catalog with category/search filters.
- Asset entries include dimensions, orientation, scale unit, source, license,
  usage rights, review status, supported twin kinds, LOD metadata, and texture
  budget.
- Reviewed local models include Poly Haven CC0 factory facade, exterior HVAC
  unit, portable generator, security camera, and covered car, plus six Kenney
  CC0 landscape models. Reviewed catalog entries provide static thumbnails and
  on-demand 3D previews. The covered car is an illustrative generic vehicle,
  linked only to a compatible tenant robot twin; it does not represent a
  specific fleet asset. The building facade is not a complete surveyed
  building.
- Phase 6C is complete at the software/catalog boundary: searchable metadata,
  thumbnails and previews, scale/orientation validation, twin-kind enforcement,
  license provenance, and procedural fallbacks are implemented. The facade is
  not a complete surveyed building; the service truck, crate, and Fox entries
  are placeholders; exact building and robot assets remain external evidence
  gates and must not be inferred to be surveyed or physically installed.
- `POST /api/v1/estate-layout/assets/validate` validates allowlisted paths,
  model size, GLB declared length and chunk structure, glTF 2.0 metadata,
  declared buffer bounds, local resource references, textures, and finite
  POSITION accessor bounds/data ranges, including sparse accessors. Required
  extensions must be supported by the selected renderer, and unsupported
  material extensions are rejected. Remote resource URIs are rejected.
  Validation traverses the default scene graph, transforms POSITION bounds
  through node matrices/TRS and catalog model orientation, and returns source
  bounds/dimensions plus the uniform scale needed to match catalog dimensions.
  Uniform-scale assets are rejected when their per-axis scale factors differ
  by more than 2% or require a non-finite, non-positive, or greater-than-100
  scale. The five bundled Poly Haven models have regression-tested oriented
  dimensions; the camera test specifically verifies its rotated axes, and the
  covered-car test verifies its vehicle axes and uniform scale. The renderer
  applies catalog dimensions/orientation and anchors reviewed models
  bottom-center. Procedural fallback remains available when a model cannot
  load. These checks validate file geometry against catalog metadata, not
  survey accuracy, complete-building fidelity, or the remaining asset-library
  coverage.
- `POST /api/v1/estate-layout/{estate_id}/assets/{asset_id}/instances`
  creates an independently named hierarchy instance. Operational asset
  instances for vehicle, robot, equipment, and sensor categories require a
  tenant-scoped `canonical_twin_id` of a supported device kind. Static reviewed
  building and landscape geometry may be placed without a device twin. A
  visual link alone does not imply live telemetry or a physical installation.
- Bundled vehicles, robots, and equipment remain explicitly labeled
  placeholders until source, scale, license, and review status are verified.
- The Kenney landscape catalog also includes stylized corn stage C and wheat
  stage B meshes, with dimensions measured from model bounds. These are
  illustrative crop forms, not cultivar-accurate plants or field observations.

## 6D scene-authoring workflow

- The estate hierarchy supports viewport and outliner selection, Ctrl/Cmd
  multi-select, Shift range selection, and Ctrl/Cmd+A selection.
- Layout edit mode supports rename, duplicate, delete confirmation, hide/show,
  lock/unlock, parent/zone assignment, numeric transforms, snapping, and staged
  transform save/discard behavior.
- Draft transforms support undo/redo and browser-local autosave/recovery.
- `GET/PUT /api/v1/estate-layout/{estate_id}/authoring-draft` persists server-side
  drafts and the last 20 draft history entries. Draft updates use optimistic
  version checks; `POST .../authoring-draft/discard` removes the current draft.
- Node `hidden` and `locked` metadata is validated and audited through existing
  estate-node update APIs. Locked nodes cannot be transformed in the editor.
- Scene document import/export remains tenant-scoped, schema-versioned,
  permission-gated, and restricted to blank targets for import.

## 6E operational twin bindings

- `GET /api/v1/estate-layout/{estate_id}/operational-bindings` resolves
  estate-node canonical twin IDs against tenant-scoped digital-twin devices.
- Responses distinguish bound, unavailable, unknown, fresh/stale, online/offline,
  simulation, configured adapter, and physically verified states.
- Missing canonical records do not create or imply a live asset. Binding data
  is timestamped and read-only.
- Scene hierarchy edits use estate-node APIs only; they do not emit device
  commands or mutate canonical device configuration.
- Physical control remains subject to existing control permissions,
  commissioning, interlocks, confirmation, and audit gates.

## 6F acceptance contract

- `GET /api/v1/estate-layout/acceptance` exposes a versioned evidence summary,
  placeholder inventory, target scene baseline, measured/not-measured metrics,
  supported viewport profile, and unsupported workflows.
- Performance load time, FPS, memory, and interaction latency are not fabricated;
  the scene records measured browser values after its 3-second sample and stores
  the latest sample in browser session storage. Values remain `not-measured`
  until real browser/device evidence is captured; memory is unavailable where
  the browser does not expose it.
- Automated backend, frontend scene, coordinate, and tenant-isolation coverage is
  recorded separately from hardware and survey validation.
- Reduced-motion browser preference is detected by the 3D scene UI and reduces
  presentation dependence on motion; the scene does not imply physical hardware.

## Extension constraints

- Prefer GLB/glTF 2.0 for new interoperable assets.
- Keep source assets where licensing permits and retain license metadata beside the asset.
- Preserve tenant isolation and `zones.manage`/`devices.manage` authorization boundaries.
- Do not silently migrate existing customer geometry when a blueprint or coordinate format changes.
- Record provenance for every spatial value and require a named source for surveyed or imported claims.
