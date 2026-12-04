# Phase 6F Scene Acceptance Record

**Status:** Phase 6 software implementation and 6F automated acceptance are
complete. Customer survey, exact production-model, tablet/hardware capture,
and physical commissioning evidence remain separate external gates.

## Acceptance model

The 3D scene is a simulation-first software view. It is not a claim of a
survey-grade site model, a physically verified asset inventory, or operational
hardware control.

The software-only evidence is exposed by:

- `GET /api/v1/estate-layout/demo-contract`
- `GET /api/v1/estate-layout/acceptance`
- `GET /api/v1/estate-layout/operational-bindings`

## Capability matrix

| Capability | Software status | Physical or external status |
| --- | --- | --- |
| Estate hierarchy authoring | Verified | Not required |
| Blueprint instantiate/clone/diff | Verified | Not required |
| Coordinate conversion | Verified in software | Survey evidence not available |
| GeoJSON import | Verified in software | Source/survey evidence not available |
| GLB/glTF catalog validation | Verified | Production model licenses require review |
| Operational twin binding | Verified | Physical adapters are not commissioned |
| Browser performance baseline | Instrumented and preliminary desktop values recorded | Repeatable desktop/tablet evidence required |
| Tablet/touch acceptance | Viewport/touch guards implemented | Device acceptance required |
| Physical scene control | Guarded and disabled by commissioning policy | Phase 12 |

## Placeholder inventory

Bundled vehicle, truck, crate, and Fox models are placeholders. They must not
be described as exact estate assets. Use names, dimensions, source, and license
status from the scene asset catalog. Procedural sensor geometry is the approved
fallback when no verified model exists.

## Repeatable demo flow

1. Authenticate as a tenant administrator.
2. Open the estate dashboard and explain that telemetry is simulation/configuration data.
3. Open `/3d-scene` and select the layout preview.
4. Create or clone a starter estate.
5. Select hierarchy nodes and show inferred/imported/surveyed labels.
6. Add or inspect a reusable building, zone, or asset placeholder.
7. Stage a move/rotate/resize and save it.
8. Demonstrate discard/conflict recovery.
9. Open operational binding status and explicitly distinguish unavailable,
   simulation, configured, and physically verified records.
10. End with the placeholder and hardware limitations.

## Automated evidence

- Estate hierarchy pytest suite: `tests/test_estate_hierarchy.py`
- Scene page Jest suite: `frontend/__tests__/scenePage.test.js`
- Estate renderer Jest suite: `frontend/__tests__/EstateScene.test.js`
- Scene bookmark tests: `tests/test_scene_bookmarks.py`

## Desktop browser evidence

Recorded on the integrated Chromium browser against the local development
services with an authenticated administrator:

- The scene loaded with tenant 1, 14 zones, and 26 simulation-backed assets.
- The `Phase 6 Edit Smoke` industrial layout was opened and contained 5 inferred
  hierarchy objects.
- A layout node was selected and staged with position `(2, 1, 3)` meters,
  dimensions `(201, 0.3, 161)` meters, and Y rotation `5` degrees.
- The staged transform was saved, the browser was reloaded, and the layout was
  reopened. The persisted node showed the same position and dimensions.
- The Chromium runtime reported 126 FPS and 228 ms pointer interaction latency
  during the browser pass.
- A final clean integrated-browser pass loaded the authenticated scene with
  14 zones and 26 assets at 1600x900, reporting 108 FPS. The live estate view
  exposed 14 inferred zone layouts and 26 tenant simulation-backed assets.
- Selecting the populated smoke estate and opening the site-layout view showed
  the hierarchy; configuring it with an explicitly inferred coordinate origin
  made the MapLibre context report `ready`, with visible OpenStreetMap
  attribution and `Coordinate provenance: inferred`.
- The integrated browser context was fixed at 1600x900 for this pass, so the
  1024/1280/1440/tablet matrix remains a separate capture requirement.
- Scene data remained clearly tenant-scoped and labeled inferred/simulation;
  no survey, physical control, or live-camera claim was made.
- Memory and initial-navigation load values were not fabricated because the
  available browser context did not expose a compatible memory measurement.

## 6H software asset and view record

- Demonstration estate: `Aegis software-first demonstration estate`, a
  configurable simulation-only starter estate. It is not a surveyed customer site.
- Map provider: MapLibre GL with public OpenStreetMap raster tiles as the
  development fallback. Production deployment requires a configured and
  approved style/provider; attribution is shown by MapLibre.
- Reviewed local models: Poly Haven factory facade, exterior HVAC unit,
  portable generator, security camera, and covered car; six Kenney Nature Kit
  landscape models. Each catalog entry retains source, dimensions, orientation,
  license, usage rights, review status, and uniform-scale policy.
- Live estate verification: estate 3 contains persisted hierarchy nodes for the
  factory-facade sample, exterior HVAC unit, portable generator, perimeter
  camera model, covered utility car, and oak landscape. HVAC, generator,
  camera, and covered-vehicle instances are linked to canonical tenant twins;
  facade and oak nodes remain static geometry with no live-device implication.
- Placeholder models: bundled utility vehicle, service truck, equipment crate,
  and Fox are explicit placeholders until source and exact physical identity
  are reviewed.
- Operator views: geographic overview, estate overview, building exterior,
  asset inspector, operations, top, front, side, and isometric. Views retain
  provenance labels and never imply live camera footage.
- Automated acceptance: estate hierarchy, scene page, estate renderer, map
  conversion/fallback, coordinate round-trip, and placeholder/twin checks.

## Phase 10 desktop visual review — 2026-11-30

- Created the three-acre starter estate through the authenticated API on a
  disposable SQLite instance, then opened **Aegis 3-Acre Innovation Estate**
  in the scene workspace at 1440 × 900 in Chrome with software WebGL.
- The rendered site-layout view showed five zones, one laboratory building,
  three rooms, and six reviewed model instances in its 15-object outliner.
  The viewport identified all 15 hierarchy objects as inferred and displayed
  the sample facade and planning footprints. The adjoining properties panel
  identified the layout units in meters and degrees.
- The operational twin separately showed 14 zones and 29 assets, all classified
  as simulated in this clean seed. The earlier 26-asset performance recording
  used a different dataset.
- The layout banner incorrectly said the preview contained no linked devices,
  and the properties dock dropped the selected hierarchy object's kind. The
  revised banner points to the linked twin references and the operational
  view. Selecting Exterior HVAC Unit after the fix showed **Equipment ·
  Inferred** and the linked twin's **simulation · fresh · unverified** status.
  The scene-page regression checks the banner and selected object kind.
- Network restrictions blocked OpenFreeMap and an external font request. The
  geographic panel showed that map tiles were unavailable, and the site-local
  viewport and outliner remained usable. Chrome's accessibility tree exposed
  the named scene outliner and properties landmarks, search box, and shortcut
  checkbox. A separate 820 × 1180 touch-emulation run timed out waiting for
  the operational outliner after sign-in. Screen-reader speech and physical
  touch-device behavior remain open.

## Open browser and hardware acceptance

The software acceptance matrix covers:

- 1024x768 desktop: no coarse touch, desktop controls
- 1280x720 desktop: desktop profile
- 1440x900 desktop: wide desktop profile
- 820x1180 tablet: coarse pointer and 44 px touch-target guards

Actual screenshots, provider attribution captures, touch hardware behavior,
reduced-motion device behavior, load-time measurements, and repeatable frame
memory/latency results remain external evidence and are not inferred by the
software matrix.

The following values must be measured on the supported browser/device profile
before publication:

- initial scene load time
- frame rate
- memory
- interaction latency
- 1024px, 1280px, 1440px, and tablet viewport behavior
- touch selection/edit/save/reload behavior
- low-performance and offline interruption behavior
- survey or as-built control points
- licensed real models
- commissioned physical devices

The software-side state instrumentation now exposes:

- browser offline/online transitions;
- viewport profiles for compact, tablet, 1280px desktop, and wide desktop layouts;
- coarse-pointer/touch canvas guards;
- FPS below 30 and interaction latency above 250 ms classifications;
- reduced-motion preference status;
- model-load procedural fallback labels;
- stale data and unavailable state labels.
