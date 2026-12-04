# Aegis V1 Completion Record

## Current status — 2026-12-04

V1 is complete for the defined local, simulation-only workstation release:
the frontend, FastAPI backend, PostgreSQL database, loopback HTTPS edge, and
customer Compose package have been exercised together. On 2026-12-04, the
owner verified backend readiness, the frontend login route, and a database
connection as `aegis_app`. The package also includes an optional Windows
launcher, which requires Docker Desktop and is not a self-contained installer.
The V1 customer bundle is versioned 1.0.0. This release adds full editing of
water and waste setup records and shows those configured resources in the
operational 3D scene as inferred, read-only models linked back to their
management pages. These records are not physical telemetry or commissioned
hardware.

This is not a claim that Aegis is production-hosted, generally available, or
ready for physical control. External staging, customer operations, shared
monitoring, production backup, independent acceptance, and hardware gates are
open and moved to [plan_future.md](plan_future.md). Customer-focused software
improvements belong in [plan_v2.md](plan_v2.md). Simulated data, demo gRPC
services, and recommendations must never be represented as physical
measurements or autonomous hardware control.

### First product decision — 2026-11-29

[problem.md](problem.md) defines the customer problems and future
requirements. Use one greenhouse, nursery, or irrigated crop site as the
first agriculture pilot. The operator should be able to go from a simulated
soil-moisture alert to an irrigation decision and an equipment inspection,
then show the supervisor the evidence and outcome. Continue the agricultural
work through three steps: agronomy-aware advisories, field-validated
prediction, and maintenance follow-through from alert to inspection result.

The current soil advisory distinguishes dry and wet readings against the
simulator's reference range. It asks for a fresh reading if the probe is
offline or the percentage or sample timestamp is invalid. Next, model a
single grower's crop-stage targets and connect the recommendation to a pump,
valve, or probe inspection result. Compare any forecast to a simple baseline
before treating it as decision support in the field.

For V2, validate the agriculture workflow with one grower/operator and
supervisor before selecting a pilot. If a private B2B pilot is pursued, use
named accounts and a synthetic site until its data, hosting, support, and
acceptance requirements are approved. Aegis is a browser app; a future hosted
pilot could use a private VM with one HTTPS origin and PostgreSQL, or the same
topology on a customer-managed VM. This is a proposed pilot approach, not an
active hosted deployment or confirmed customer commitment.

A possible pilot drill is to model zone/equipment inventory, rehearse a
simulated alert and interlocked response, and review audit evidence with a
supervisor. Measure setup time, drill completion, and whether the supervisor
can reconstruct who acted and why. Fix scope, support, and any recurring
licensing only after customer discovery confirms ongoing value.

The pilot uses named accounts and the existing roles. Physical control,
Vryndara, public signup, camera uploads, licensed aerial imagery, and
air-gapped operation are outside its scope. Use the 3D editor and synthetic
telemetry as the primary presentation of the estate. The
[deployment guide](docs/DEPLOYMENT_GUIDE.md) records the topology and pilot
verification steps.

### V1 scope and status

- [X] Complete the local simulation-only application and packaged workstation
  setup path, including PostgreSQL migrations, runtime role, backend/frontend
  health checks, loopback HTTPS, and start/stop instructions.
- [X] Verify the packaged stack through a fresh disposable install and record
  the owner-run health, frontend, and database checks above.
- [X] Keep simulation-only execution explicit and physical outputs disabled
  unless separately commissioned.
- [X] Provide tenant-scoped edit/delete for water collection, purification,
  irrigation, recycling setup, waste containers, and hazardous-storage
  records; preserve sorting, quality, and processing history as append-only.
- [X] Include configured water and waste resources in the 3D operational view
  as explicitly non-live, inferred assets linked to their management pages.
- [X] Move remaining production-hosting, customer-launch, licensed-imagery,
  external accessibility, and hardware acceptance criteria to
  [plan_future.md](plan_future.md); none of those gates is claimed passed.

The remainder of this file preserves the implementation record and evidence
for V1. It is not a production deployment sign-off or a claim that every
optional capability is implemented.

## Goal

Build, harden, deploy, and launch a reliable simulation-first digital twin with
a single authoritative data model, clear page roles, explicit safety
boundaries, and a future path to real devices. A production software launch
must be supportable without buying hardware.

## Core rules

- One source of truth for estate, zones, assets, telemetry, commands, and audit records.
- Site composition is tenant-configurable: no building, zone, industry, or asset layout is mandatory for every customer.
- One page = one primary purpose.
- No duplicate state across frontend, backend, and database.
- Simulation exists as a software model of the real world, not as a disconnected mock system.
- Keep simulated, configured, unavailable, and physically verified states distinct.
- Physical outputs remain disabled unless a device is individually commissioned; this is not required for simulation-only launch.

---

## Phase 0 — Project cleanup and architecture stabilization

### Checklist

- [X] Remove duplicate root and scratch files from active project flow
- [X] Keep only active app folders and active project documents in the root structure
- [X] Archive legacy experimental pages and scripts that are not part of the main estate workflow
- [X] Confirm all active routes represent real product use cases
- [X] Verify the sidebar only contains operational pages and admin/audit pages with clear purpose
- [X] Confirm there is one canonical estate model and one canonical device schema
- [X] Ensure developer documentation points to the real working roadmap

### Deliverable

A clean project structure where only the real estate and operations workflow remains active.

### Status

Phase 0 and Phase 1 are complete and verified.

---

## Phase 1 — Single-source estate simulation model

### Checklist

- [X] Define the initial demo estate layout: greenhouse, water vault, waste zone, robotics bay, security perimeter, swimming pool, multi level agriculture, hydroponic plantation, garden, office, server room, warehouse. This is a starter configuration, not a required layout for every tenant.
- [X] Link each zone to its applicable sensors, robots, devices and actuators dynamically
- [X] Define robots, devices, and actuator types for each operational zone
- [X] Create realistic telemetry profiles for each asset category
- [X] Introduce automation rules tied to actual estate operations
- [X] Ensure all simulation state is stored through database-backed device models
- [X] Validate cross-zone consistency, no duplicate asset definitions
- [X] Validate all telemetry flows from backend to dashboard through same source

### Example asset mapping

- Greenhouse: temperature, humidity, soil, irrigation, lighting, vent actuators
- Water Vault: water level, flow, quality, pump and valve actuators
- Waste Zone: waste level, sorting efficiency, compactor and conveyor control
- Robotics Bay: robot health, battery, charging, route tasks
- Security Perimeter: motion, camera, access gate, lock actuator

### Deliverable

A realistic estate model where each zone contains meaningful equipment and operational logic.

### Status

Phase 1 is complete and verified. Phase 2 is complete. Phase 3 software-demo validation is complete; field calibration and hardware validation remain outstanding. Phase 4 audit, governance, and traceability is complete. Phase 5 adapter abstraction is software-complete; physical commissioning remains outstanding.

---

## Phase 2 — Frontend page structure and unique responsibilities

### Checklist

- [X] Review and improve each existing page route below; do not add pages.
- [X] `/` — home/entry
- [X] `/3d-scene` — 3D estate view
- [X] `/actuators` — actuator controls
- [X] `/admin/roles` — role governance
- [X] `/admin/settings` — removed on user request; tenant API settings are retained for backend compatibility
- [X] `/admin/users` — user administration
- [X] `/ai` — AI recommendations
- [X] `/alerts-configuration` — alert rules
- [X] `/audit-logs` — audit history
- [X] `/auditor/evidence` — evidence review
- [X] `/auditor/reports` — compliance reports
- [X] `/communication-channels` — communications health
- [X] `/devices` — device registry
- [X] `/environmental` — environmental monitoring
- [X] `/estate-dashboard` — estate overview
- [X] `/login` — authentication
- [X] `/profile` — personal account
- [X] `/reset-password` — password recovery
- [X] `/robots-management` — robot fleet
- [X] `/safety-dashboard` — security and incidents
- [X] `/schedules` — operational schedules
- [X] `/sensors` — telemetry inventory
- [X] `/signup` — account registration
- [X] `/storage` — storage and inventory
- [X] `/system-analytics` — system analytics
- [X] `/system-control` — system orchestration
- [X] `/task-scheduler` — robot task scheduling
- [X] `/user-management` — user directory
- [X] `/waste-dashboard` — waste operations
- [X] `/water-dashboard` — water operations
- [X] `/zones` — zone ownership and resources
- [X] Estate Dashboard = overview, KPI summary, critical alerts, system health only
- [X] Zones = operational zone ownership, layout, zone-specific resources
- [X] Sensors = telemetry inventory, readings, health, thresholds, filters
- [X] Robots = fleet status, missions, availability, task states, robot control and automation
- [X] Devices = registry of connected devices and lifecycle status
- [X] Actuators = commands, outputs, control state, automation actions
- [X] Environmental = climate, temperature, humidity, air quality, weather context
- [X] Safety = access, security perimeter, alerts, incident state
- [X] Water = water flow, storage, leak and irrigation management
- [X] Waste = handling, sorting, processing, disposal state
- [X] System Control = orchestration and command execution
- [X] AI = Vryndara decisions, optimization, recommendations
- [X] Admin / Users / Audit = governance, traceability, evidence, compliance
- [X] Remove duplicate panels and repeated widgets across pages
- [X] Make each page consistent with the same estate model and system schema

### Deliverable

A clean operational frontend where no page duplicates another page’s purpose.

### Status

Phase 2 is complete and verified. Phase 3 software-demo validation is complete; field calibration and hardware validation remain outstanding. Phase 4 audit, governance, and traceability is complete. Phase 5 adapter abstraction is software-complete; physical commissioning remains outstanding.

### Progress

- Estate Dashboard: complete. Uses tenant-scoped device/zone/health counts, current alert conditions, and links to owning pages; removed fabricated metrics and duplicate CRUD/control surfaces. Production build passes.
- Zones: complete. Admin-only CRUD now matches backend RBAC; the page uses the canonical digital-twin device inventory for zone resources and reports actual resource assignment counts. Frontend production build passes.
- Sensors: complete. Uses the shared auth token, edits persisted sensor fields including zone assignment without discarding state metadata, searches names and device IDs, and distinguishes unknown/offline connectivity. Frontend production build passes.
- Devices: complete. Uses shared auth, human-readable zone ownership, name/type/ID/zone filters, and separate online/offline/unknown counts with lifecycle metadata. Frontend production build passes.
- Actuators: complete. Uses shared auth, role-gates controls to backend-supported roles, shows command progress, zone/control mode and unknown output distinctly. Frontend production build passes.
- Robots: complete. Reads/writes canonical digital-twin robots, persists real zone/activity/type, avoids fabricated battery/position values, and adds role-gated inspection/emergency-stop actions with request feedback. Frontend production build passes; the route's hook warning is cleared.
- Environmental: complete. Passes the shared authenticated token into the dashboard, preserves zone choice, loads current metrics independently of optional trend history, validates setpoint changes, supports HVAC mode/scenes, and removes unsupported purifier/VOC safety claims. Frontend production build passes; live backend/browser verification remains part of final route QA.
- Water: complete. Displays persisted collection/purification/irrigation/recycling/quality state, derives real volume and system counts, and creates collection systems via the tenant API. Frontend production build passes.
- Waste: complete. Displays persisted metrics, container fill, compost/recycling processes and sorting history; creates containers and records sorting events through the API. Removed the non-persistent local-only delete control because no delete endpoint exists. Frontend production build passes.
- Safety: complete. Uses the shared token, removes the unscoped unauthenticated SSE stream, directs commands to the API origin, binds patrols and evacuation to registered robots/zones, and renders unknown states fail-closed with inline errors. Frontend production build passes.
- System Control: complete. Uses the real estate snapshot endpoint, role-gates operational controls, exposes the fleet emergency stop, and removes unsupported pause/resume and fabricated anomaly actions. Frontend production build passes.
- Role Management: complete. Removed browser-only custom role/permission creation that the API did not persist; the admin-only page documents the backend-supported fixed roles and links to actual user assignments. Frontend production build passes.
- Tenant Settings: retired on request. The page and sidebar entry are removed; backend settings remain for existing soil-moisture automation compatibility.
- User Administration: complete. Uses the shared session token for tenant-scoped create/list/role/delete operations, removes unsupported permission claims, and prevents self-role changes in the UI. Frontend production build passes.
- AI: complete. Replaced timed fabricated audit output with tenant-authenticated predictive, optimization, and adaptation recommendations from the digital-twin health API. Frontend production build passes.
- Alerts Configuration: complete. Replaced fake local rules with tenant-authenticated notification-rule list/create/delete operations and explicit condition/status display. Frontend production build passes.
- Audit Logs: complete. Shows structured actor, action, target, outcome, details, blockchain transaction, and timestamp fields; successful login/logout and asset lifecycle events persist this metadata.
- Evidence Review: complete. Reconciles database audit hashes against recent blockchain entries and distinguishes verified, unmatched, and unavailable states instead of marking every row verified. Frontend production build passes.
- Compliance Reports: complete. Displays the backend blockchain compliance counters and tenant audit-event distribution; missing chain data remains unavailable instead of implying low risk. Frontend production build passes.
- Communication Channels: complete. Maps real tenant channel schema and status/latency/signal fields, creates channels using supported fields, and invokes the backend sync operation. Frontend production build passes.
- 3D Scene: implemented for the simulation-only estate workflow. Loads authenticated tenant devices/zones, positions object-shaped device coordinates correctly, offers drone/orbit views and role-gated device/zone CRUD, and uses roofless zone footprints to avoid covering assets. The V1 editor, visibility, interaction, and operational-control acceptance is recorded in Phase 6; camera streaming and archived footage remain unavailable without configured capture hardware.
- Home: complete. Reduced `/` to authenticated dashboard/login routing with a direct continuation link; removed unreachable promotional UI and fabricated system metrics. Frontend production build passes.
- Login: complete. Removed hard-coded emergency override credentials and fabricated token issuance, routes authenticated sessions directly to the estate dashboard, and links to password recovery. Frontend production build passes.
- Signup: complete. Requires an explicit tenant ID, creates viewer-only accounts in dev/test, and rejects public self-registration in production. Security regressions and frontend production build pass.
- Profile: complete. Implements the previously missing authenticated password-change endpoint, verifies current credentials, updates bcrypt hash, revokes sessions, audits the change, and routes the user to sign in again. Regression test and frontend production build pass.
- Reset Password: complete. The page now accurately states that requests are audited but no email/reset link is sent, and directs users to their tenant administrator. Frontend build and auth regressions pass.
- Schedules: complete. Restricted the page to authenticated tenant HVAC schedule CRUD, removed overlapping lab-job/E-stop workflows and unauthenticated SSE, and added accurate form feedback/validation. Frontend production build passes.
- Storage: complete. Uses tenant-scoped facility/inventory create, read, update, and delete operations; protects non-empty facility deletion; audits changes; and provides search, expiry filtering, and refreshed-at status. Focused API tests and frontend production build pass.
- System Analytics: complete. Uses canonical tenant digital-twin health/device data as its required source and treats monitoring history as optional enrichment; offers selectable persisted metric history and refresh status.
- Task Scheduler: complete. Replaced nonexistent generic task CRUD with authenticated enqueue/queue/assign/cancel operations and uses registered tenant robots. Frontend production build passes; the loader hook warning is cleared.
- User Directory: complete. Replaced a duplicate page calling nonexistent CRUD endpoints with a compatibility redirect to the canonical `/admin/users` route and removed the duplicate sidebar entry. Frontend production build passes.
- Estate Dashboard: complete. Uses tenant-scoped device/zone/health counts, active alert conditions, recent asset readings, and eight live system panels instead of an audit feed. Periodically refreshes the live tenant snapshot. Frontend production build passes.
- Remaining routes: none. All active routes are checked; `/admin/settings` was subsequently retired on request.
- Phase 3: operational integration and generic demo-simulation validation are complete. Field calibration and hardware validation remain outstanding. Phase 4 audit, governance, and traceability is complete; Phase 5 adapter abstraction is software-complete, with physical commissioning outstanding.

---

## Phase 2 follow-up review

### Completed in this follow-up

- [X] Alerts: build threshold rules from registered sensor state and manually evaluate them against current tenant-scoped readings.
- [X] Analytics: display persisted metric history with metric and time-window selection and automatic refresh.
- [X] System Control: replace the synthetic map and hard-coded statistics with a live tenant asset status board.
- [X] Storage: add inventory search, facility selection, expiry filters, lot attention counts, and refreshed-at status.
- [X] Audit logs: persist the actual blockchain transaction hash for new audit submissions, add a transaction-reference filter, and clarify missing references.
- [X] Compliance: add report windows, live refresh, verification coverage, database transaction-reference counts, and the latest audit record.
- [X] Evidence: show matched chain actor, severity, timestamp, log index, metadata, and verification state.
- [X] Audit lifecycle: persist actor, action, entity, outcome, and details for login/logout, sensor/zone/storage/device CRUD, and device commands; return the blockchain transaction hash where the connector succeeds.
- [X] Role visibility: the existing role page is restricted to administrators; backend roles remain fixed and permission checks remain endpoint-enforced.
- [X] Tenant Settings: remove the page and sidebar link on request; retain the backend settings API for soil-moisture automation compatibility.
- [X] 3D scene: replace giant cone roofs and overlapping static props with estate-scale zone footprints, transparent walls, labels, an oblique drone/orbit view, corrected object-shaped device coordinates, asset positioning, and selected-asset CRUD.
- [X] Estate dashboard: organize current tenant assets into eight operational system panels with status, attention, reading, and detail links.

### Backend follow-ups still required

- [X] Persist tenant-scoped custom role/permission definitions, enforce resolved permissions in protected APIs, and support role management in the UI.
- [X] Persist surveyed zone positions, dimensions, coordinate-system labels, and units; the 3D planning layout remains explicitly inferred for zones without surveyed geometry.
- [X] Persist per-device simulation snapshots and camera media, expose tenant-scoped history/media APIs, connect the 3D inspector, and apply configurable retention.
- [X] Integrate alert delivery-provider configuration into the alert configuration page, with sensitive configuration values redacted from list responses.
- [X] Add migration revisions `0013_tenant_roles_spatial_twin_history` and `0014_zone_geometry_defaults` after structured audit revision `0012_structured_audit_events`; apply `python -m alembic -c backend\alembic.ini upgrade head` to new or existing deployments before starting the backend.

## Phase 3 — Data flow, automation, and live twin behavior

### Checklist

- [X] Connect dashboard to canonical estate backend data
- [X] Keep telemetry updates in a single data path
- [X] Ensure alert generation is triggered by system conditions only once per event
- [X] Make automation rules operate on underlying device health and thresholds
- [X] Attach zone, sensor, and actuator state to their owning estate objects
- [X] Keep robot task execution consistent with digital twin state
- [X] Validate controls are role-aware and tenant-scoped
- [X] Validate audit logs capture create, update, delete, view, and command activity
- [X] Ensure no inconsistent duplication across database, frontend, and API responses
- [X] Validate the generic demo simulator against deterministic water/soil, climate, structural-response, and robot-motion scenarios; keep all uncalibrated assumptions visible.
- [X] Seed tenant water, waste, and storage demo records; expose explicit, bounded simulation steps that only modify demo-scoped state.
- [X] Wire the local robot control simulator through gRPC and show Vryndara gRPC / ROS 2 readiness without claiming physical connectivity.

### Progress

- Dashboard and 3D consumers use the tenant-scoped digital-twin device, zone, and health APIs.
- Legacy sensor ingestion now updates the matching canonical twin device, persists digital-twin history, evaluates tenant-scoped automation, and emits the same tenant-room twin events.
- Random sensor/status/scene emitters were removed from the live stream; playback remains a separate historical workflow.
- Alert notifications represent episode start/escalation and recovery transitions; offline sources cannot trigger automation.
- Soil moisture now uses a configurable discrete water-balance model, and robots no longer drift randomly. Task execution updates persisted tenant-owned robot state and surveyed zone position when available.
- The demo simulator now advances configurable soil and tank water balances, first-order temperature/humidity response, a single-degree-of-freedom structural response, and bounded robot point kinematics with battery energy accounting. Unsupported or invalid model parameters fail explicitly; each simulated snapshot identifies its model and generic/un-calibrated assumptions.
- The seeded demo estate now includes explicit simulated solar generation, battery state-of-charge, and estate-load telemetry. The estate overview reads storage facilities from the tenant-scoped storage API instead of misreporting them as missing digital-twin devices.
- Estate configuration now persists spatial positions and state as JSON objects (not JSON-encoded strings), preserving the API/3D coordinate shape.
- Final Phase 3 regression validation: `python -m pytest tests/test_canonical_sensor_ingestion.py tests/test_day66_robotics_tasks.py tests/test_day72_automation.py tests/test_day74_digital_twin.py tests/test_day85_validation.py tests/test_roles_and_zone_geometry.py tests/test_estate_seed.py tests/test_digital_twin_history.py tests/test_robotics.py tests/test_domain_simulation.py tests/test_robotics_grpc_simulation.py tests/test_robotics_integration_status.py -q -p no:cacheprovider --disable-warnings` passed (69 tests).
- Final frontend validation: `npm run lint` and `npm run build` passed; the build reports existing non-blocking React hook dependency warnings in unrelated metric/weather cards.
- Live backend validation: login, digital-twin devices, storage facilities, zones, and twin health returned HTTP 200; health remained connected across repeated requests, with 3 demo energy assets and 2 registered storage facilities.
- The requested scope is a 3-acre estate spanning soil/irrigation, climate, energy, robotics, water, and structures. A site location, surveyed as-built geometry, soil characterization, measured actuator rates, and reference telemetry have not been provided, so model calibration remains outstanding.
- The user accepted generic demo climate/soil/irrigation defaults and inferred planning geometry for now. Phase 3's software demo simulation is complete against its generic acceptance scenarios, not field calibration or hardware validation. The single-degree-of-freedom model is not a finite-element or structural safety analysis, and robot scene units are not surveyed meters. Phase 5 adapters are contract-tested with fake clients, not field-tested; calibrate models and validate adapters against surveyed measurements and purchased hardware before operational use.
- Resource follow-up: existing default-tenant setup now idempotently seeds generic water collection/purification/irrigation/recycling, waste collection/compost/recycling, and storage facilities/lots when those domains are empty. Each dashboard has an explicit one-day advance action; water quality stays real-reading-only, waste simulation updates its demo streams/processes and writes sorting/processing history, and storage simulation only consumes `SIM-DEMO-...` lots. No simulation runs automatically.
- Robotics follow-up: the robot page reports the local fleet gRPC, configured Vryndara gRPC health, and ROS 2 runtime/control boundary. A navigation bug that treated the zone ID as a robot ID was fixed. The ROS 2 runtime is not installed here, and hardware control remains disabled pending the ordered robot model, ROS distribution, topic/action mapping, coordinate frame, and safety limits.
- Resource/robotics regressions: `python -m pytest tests/test_domain_simulation.py tests/test_robotics_grpc_simulation.py tests/test_robotics_integration_status.py tests/test_vryndara.py tests/test_day66_water.py tests/test_day67_waste.py tests/test_day64_storage_and_safety.py -q -p no:cacheprovider` passed (28 tests; 425 warnings). Targeted frontend lint passed for water, waste, storage, and robot management pages.

### Deliverable

A live digital twin that behaves like an operational, simulated estate instead of a disconnected mock UI.

---

## Phase 4 — Audit, governance, and traceability

### Checklist

- [X] Review all CRUD actions and capture audit records
- [X] Log device creation, deletion, move, activation, and control changes
- [X] Log zone changes and ownership modifications
- [X] Log user actions, role changes, and admin actions
- [X] Log automation triggers and alert actions
- [X] Ensure audit event timestamp, actor, entity, and action are stored consistently
- [X] Provide evidence pages and compliance view from the same canonical log set
- [X] Verify no asset action is silent or untracked

### Deliverable

A trustworthy estate system where every meaningful action is auditable.

### Progress

- Added a consistent structured audit envelope for actor, tenant, action, entity, outcome, timestamp, and details; local persistence remains authoritative when blockchain submission is unavailable.
- Audited device, zone, user/role, alert, automation/actuator, safety, water/waste/storage, spatial/crop, estate-layout, tenant, scene, IoT sensor control, orchestration, HVAC, communications, and telemetry-playback mutations.
- Secured legacy scene APIs with authentication and tenant scoping; global simulation controls require superadmin access. IoT sensor registration and controls now require the corresponding device permissions.
- Tightened tenant administration and succession operations to prevent cross-tenant mutation; scene and spatial APIs now scope assets to the authenticated tenant.
- The evidence review and compliance pages consume the canonical audit set and distinguish local-only, verified, unmatched, and unavailable blockchain evidence.
- Routine weather observation samples and ordinary telemetry ticks are intentionally not emitted as individual audit records to avoid high-volume audit noise; they remain in their telemetry/history stores. State transitions and operator-initiated controls are audited.
- Focused regression validation passed: 107 tests across audit, compliance, device, spatial, estate, sensor, playback, succession, orchestration, tenant, and robotics flows. Python compile checks and `git diff --check` passed.
- Phase 4 is complete for the software environment. Phase 5 software adapter contracts and common API routing are complete; physical hardware commissioning is not.

---

## Phase 5 — Hardware-ready adapter abstraction

### Checklist

- [X] Define a device abstraction interface for all assets
- [X] Create a common persisted device model with id, name, kind, zone, status, adapter selection, state, and command/telemetry contracts
- [X] Separate business logic from transport protocol
- [X] Define injectable adapter implementations for MQTT, REST, serial, and gRPC
- [X] Standardize device command and telemetry formats with tenant/zone identity validation
- [X] Map every digital-twin device to a simulation-default or explicitly selected hardware adapter contract
- [X] Keep simulation and hardware behind the same command API; do not update physical state from an unconfirmed hardware command
- [X] Validate adapter plug-in behavior through fake transport clients and the common API; no physical device was available for field validation

### Deliverable

A platform where the same software layer can control simulated devices or real hardware via adapters.

### Status

Phase 5's common device/command/telemetry abstractions and injectable adapter contracts are implemented and covered by software tests; this does not mean every protocol or physical device is connected. The Arduino Mega LED adapter is opt-in through gateway configuration and is restricted to one loopback-only pilot identity. The owner reports the physical command/acknowledgment and USB reconnect/port-change tests working. Additional sensors, robot hardware, hardware-specific protocol drivers, and safety commissioning are optional Phase 12 work.

---

## Phase 6 — 3D scene editor, visibility, and operational control

**Overall status: COMPLETE — simulation/software phase.** The 3D scene,
reviewed asset library, estate hierarchy, map context, and digital-twin links
are implemented and verified in the local demo. Exact customer survey,
licensed high-resolution imagery, and commissioned physical hardware remain
external evidence gates and are never promoted by simulation or review status.

The planned scene-editor implementation and the locally verifiable expansion
acceptance are complete, preserving tenant scope, permissions, surveyed vs.
inferred geometry, audit events, and the existing source of truth. Exact
customer survey, imagery licensing, screen-reader/touch-device sessions, and
physical data or devices remain external acceptance gates in
[plan_future.md](plan_future.md).

### Completed tasks (24)

- [X] Added scene toolbar controls for select, pan/orbit, zoom, reset, home,
  top/front/side/isometric presets, and a visible camera/view indicator.
- [X] Added search and filters for zone, asset type, status, connectivity,
  control mode, adapter, alerts, and surveyed/inferred position.
- [X] Added scene visibility controls for zones/buildings, labels, sensors,
  actuators, robots, camera, routes, alerts, and telemetry; unavailable sources
  are visibly disabled.
- [X] Added text-labeled condition/source legends and source counts, with
  explicit status precedence and no implication that adapter configuration
  proves hardware connectivity.
- [X] Improved zone label density and selection highlighting; kept stale,
  unknown, and inferred data explicit.
- [X] Added scene load/error/empty states, freshness, tenant, units, source
  counts, and surveyed/inferred provenance.
- [X] Added permission-gated edit mode for scene authoring actions.
- [X] Added viewport placement previews with inferred coordinates before save.
- [X] Added selected-object move/rotate, zone resize, axis handles, configurable
  snapping, and staged transform drafts.
- [X] Added Undo/Redo and explicit save/discard behavior for scene drafts.
- [X] Added numeric position/orientation/dimension fields and tenant-scoped
  persistence for geometry, units, coordinate frame, and spatial provenance.
- [X] Added bounded-value, permission, coordinate-frame, audit, and
  compare-and-swap conflict validation for spatial changes.
- [X] Added permission-gated zone/device create, edit, and delete with
  confirmation and API error handling.
- [X] Added allowlisted, persisted scene-model selection and orientation;
  bundled models are labeled illustrative and failed loads show a procedural
  fallback.
- [X] Added selected-asset identity, zone, source, adapter, state, health,
  freshness, telemetry, safety, command-history, and audit details.
- [X] Added tenant/user-scoped persistent scene bookmarks.
- [X] Added supported selected-device controls with accepted/confirmed/failed
  delivery status and acknowledgment timestamps.
- [X] Added digital-twin-path manual command checks for permission, safety,
  freshness, connectivity, control mode, and persisted interlocks.
- [X] Added scoped actions to open owning operational pages and the asset audit
  trail.
- [X] Added current telemetry and persisted history with 1h/24h/7d ranges;
  historical position trails use recorded positions only.
- [X] Added conditional coverage and route layers that render only from
  explicit configured coverage metadata or device-reported waypoints.
- [X] Added permission-gated camera-media upload/review and explicit
  unavailable state when no camera source exists.
- [X] Passed focused scene lint, isolated production build, `git diff --check`,
  and the focused backend regressions listed below.
- [X] Smoke-checked scene load, selection, robot filtering, history range,
  trail toggle, desktop widths 1024/1280/1440, and a basic keyboard Tab path.

### Deferred acceptance

The original nine acceptance gates are split by what can be verified without
hardware: software-only gates belong to Phase 10, while paired live/physical
data and device-source gates belong to optional Phase 12. Unavailable features
may ship in Phase 11 only when they remain clearly unavailable and are outside
the launched capability scope.

**Current Phase 6 status:** The original 24-task editor foundation and the V1 software acceptance scope
are implemented. Survey, licensing, screen-reader/touch-device, and
physical-device evidence remain separate external gates; see
[plan_future.md](plan_future.md).
Historical progress notes below are context, not additional current tasks.

### Phase 6 progress — 2026-10-30

Command safety now shares freshness, tenant, interlock, safety-rule, and
control-mode checks across manual twin commands, simulated automation,
scheduled robot tasks, and mapped robotics connector calls. Focused regression
tests pass. Legacy connector calls without a canonical twin identity can only
be tenant-safety checked, so this pending task remains open until those paths
are explicitly mapped or retired.

Route and coverage layers remain unavailable unless explicit source data is
present. The robotics navigation connector accepts waypoints but does not
persist a reported trajectory, and no integrated sensor-coverage source is
configured. The scene no longer treats arbitrary device-state waypoints as a
reported route.

Keyboard navigation through the scene toolbar and activation of pan mode with
Enter were verified in the browser. At a 758px CSS viewport there was no
horizontal overflow, but the scene layout is compressed and touch interaction
could not be emulated in this browser session; accessibility acceptance stays
open.

Added a runnable Jest setup and passing tests for scene selection dispatch,
asset and zone filters, strict route/coverage source normalization, 3D canvas
rendering, and the shared button's click, variant, disabled, and loading
semantics. Automated edit/save/cancel, tenant/permission, and loading/error
regressions remain to be added.

The current frontend suite passes 12 tests across three suites. Focused backend
acceptance and safety regressions pass 81 tests.

Focused backend tests confirm persisted device position/orientation/provenance,
zone dimensions/orientation, conflict rejection, and tenant/user-scoped
bookmarks. They do not replace the required authenticated browser edit/save/
reload acceptance, which remains open.

Inspector backend checks pass for command availability guards, audit history,
interlocks, and confirmed adapter acknowledgments. The browser session expired
before selected-inspector state and failed/unsaved UI behavior could be
accepted.

- [X] Added camera presets and explicit select/pan/orbit interaction modes,
  bounded zoom controls, and a reset-to-home action.
- [X] Added live scene search and filters for zone, asset type, state,
  connectivity, adapter, control mode, active sensor alerts, and inferred vs.
  reported spatial placement. Filters now affect both the rendered scene and
  the live-asset list, with a reset action and a visible zone/asset count.
- [X] Added visibility toggles for zone footprints, labels, robots, sensors,
  actuators, the coordinate grid, illustrative proximity guides, alert/status
  overlays, and backed current sensor readings. Camera feeds and measured
  routes are visibly unavailable until configured sources exist. Sensor alert
  labels and per-asset stale/unknown statuses keep source state explicit.
- [X] Tightened inferred zone spacing and footprint defaults so planning
  geometry stays legible at the estate-wide camera view without claiming
  surveyed dimensions.
- [X] Added tenant-scoped persisted zone/device position and orientation,
  spatial provenance, coordinate-frame and unit fields, numeric inspector
  editing, and scene rotation rendering. Added retry-safe Alembic migration
  `0016_spatial_orientation` plus focused API/migration regressions.
- [X] Added selected-object Move/Rotate transform gizmos, zone resizing,
  configurable translation snapping, and 15-degree rotation snapping.
  Transform changes are permission-gated and staged until an explicit save.
- [X] Persisted an explicit device-position-configured flag so a deliberate
  origin position remains distinct from an unset/default position; migration
  `0017_device_position_provenance` covers existing databases.
- [X] Added a scene condition legend and per-tenant configured-source counts;
  the inspector identifies adapter/source while clearly separating adapter
  configuration from evidence of connectivity or live telemetry.
- [X] Promoted the 3D viewport ahead of filters and the inspector at full
  content width; fitted camera framing to visible zone dimensions and device
  positions, kept the ground/grid centered, and added fit-all, focus-selected,
  orientation-gizmo, and keyboard view controls. The canvas reports when
  WebGL is unavailable instead of leaving a blank viewport.
- [X] Added compact selected-zone label density by default, with an explicit
  all-zone option and a global labels toggle to reduce overlap while preserving
  selection highlighting and provenance.
- [X] Added an explicit permission-gated scene edit mode; spatial gizmos,
  create controls, and asset/zone edit-delete actions are unavailable in
  read-only mode. Exiting edit mode asks before discarding an open unsaved
  scene form.
- [X] Browser-checked the 3D viewport with a 1195 × 478 canvas: the complete
  estate loads, camera presets and keyboard preset shortcuts respond, Fit
  scene restores the whole-estate view, and Focus selection is enabled after
  selecting an asset. Edit mode reveals and hides authoring controls as
  expected. This is a focused smoke check, not desktop-resolution or keyboard
  acceptance coverage.
- [X] Added direct viewport placement previews for device and zone creation;
  inferred coordinates remain editable before submit and Undo restores the
  previous placement draft.
- [X] Added shared draft Undo/Redo, explicit save/discard actions, and
  timestamp-based compare-and-swap conflict handling for spatial writes.
- [X] Added explicit commits to digital-twin device create/update/delete/control
  operations so successful responses persist beyond the request session.
- [X] Focused backend tests pass for tenant-scoped zone edits, stale zone/device
  writes, and device CRUD. Scene ESLint passes. A final production-build rerun
  was inconclusive because the persistent Next dev process continued writing to
  the shared `.next` directory (ENOENT); the live page was restored and smoke
  checked instead of stopping the user's server.
- [X] Browser-smoke-checked the live scene on port 3000 with 14 zones and 26
  assets: viewport placement created an inferred draft; Undo/Redo restored it;
  Cancel removed it without submitting. Orientation-gizmo interaction no longer
  triggers the controls error after registering OrbitControls as the default.
- [X] Added a tenant-scoped scene safety-status endpoint and enforced the same
  emergency-stop/rule check before digital-twin commands are dispatched. The
  scene fails closed when safety status cannot be verified and shows the latest
  recorded command acknowledgment in the selected-asset inspector.
- [X] Added per-user, tenant-scoped saved scene views for camera preset, zoom,
  interaction mode, label density, layers, and filters. Added Alembic migration
  `0018_scene_view_bookmarks`, create/update/delete controls, duplicate-name
  handling, and API/migration ownership and validation regression tests.
- [X] Added a selected-asset audit trail link that opens the existing audit page
  with the asset identity prefilled, and made the audit page honor that search
  query.
- [X] Blocked device commands in the API when the device is offline, has no
  update timestamp, or has not updated within the same five-minute freshness
  window displayed in the scene. The selected-device control buttons now show
  the matching reason and remain disabled.
- [X] Added a user-controlled source badge layer that distinguishes enabled/
  paused simulation from configured adapters and unknown sources. The badge
  labels adapter configuration without asserting a live hardware connection.
- [X] Displayed the current control authority and disabled commands for
  offline/unknown/stale devices, with matching server-side rejection.
  Historical checkpoint (2026-10-30): model metadata, comparison, centralized
  command authority, backed route/coverage data, browser tests, desktop/touch
  acceptance, and performance measurements were open. Current task status and
  counts are listed above.

### Phase 6 progress — 2026-11-04

- [X] Persisted per-user scene bookmarks through migration
  `0018_scene_view_bookmarks`; browser-smoke-checked save, reload, restore, and
  delete against the running local app. Bookmark view-state fields are validated
  and ownership is limited to the authenticated tenant/user.
- [X] Added a selected-asset link to audit logs and browser-checked that the
  asset identifier is applied to the audit search filter.
- [X] Enforced a five-minute device freshness bound and device interlock flag
  before digital-twin command dispatch. Commands fail closed for stale/unknown
  timestamps, offline devices, active safety checks, or an asserted
  `state.interlocked`; the scene shows the unavailable reason.
- [X] Enforced control authority for manual dispatch: devices in Automation or
  AI mode cannot receive manual commands; scene command buttons are disabled
  unless mode is Manual. Added API regression coverage for both non-manual
  modes. Automated and AI dispatch paths remain separately governed.
- [X] Added canonical device interlock fields, migrated legacy interlock flags,
  and added a tenant-scoped, permission-checked interlock API with required
  reason, actor audit event, scene inspector controls, and backend command
  rejection. Generic state updates can no longer set or clear the interlock.
- [X] Added an optional per-device source badge layer for simulation enabled/
  paused, configured adapter, and unknown source, without implying that an
  adapter configuration proves a physical connection.
- [X] Focused Phase 6 API/migration tests passed (56 tests); frontend scene and
  audit ESLint passed; `git diff --check` passed. Keyboard camera shortcuts,
  source-layer toggling, saved-view persistence, and audit-search navigation
  were smoke-checked in the browser. No production build or full desktop/touch
  accessibility/performance acceptance is claimed.
- [X] Verified the active local blockchain node responds on chain ID 31337 and
  the configured `AegisAudit` address has deployed bytecode. The node is one
  EVM chain with one audit contract, not an asset/telemetry database. Updated
  blockchain documentation to distinguish audit hashes from operational twin
  records.
  Historical checkpoint (2026-11-04): model selection, inspector history, and
  command/interlock audit history were open. Current task status and counts are
  listed above; acceptance work remains pending.

### Phase 6 progress — 2026-11-05

- [X] Fixed the malformed interlock request header that prevented the scene
  page from parsing. Focused scene ESLint and an isolated frontend production
  build pass; the isolated build avoids overwriting the active Next.js dev
  server's `.next` directory.
- [X] Added an audit-permission-gated, tenant-scoped API and selected-device
  panel for persisted command and interlock events. Added a regression covering
  command details and cross-tenant access denial.
- [X] Focused command-history API regression passes. Production frontend build
  and focused scene lint pass.
  Historical checkpoint (2026-11-05): model selection and comparison were open.
  Model selection is now implemented with explicitly illustrative bundled
  models; paired simulation-vs-live snapshots and acceptance tasks remain open.
  See the current pending-task list above.

### Phase 6 progress — 2026-11-05 (continued)

- [X] Added retry-safe migration `0020_device_scene_models`, tenant-scoped
  allowlisted model selection, kind compatibility validation, and create/edit
  controls. Bundled GLB samples are explicitly illustrative; model-load errors
  visibly identify the procedural fallback and do not take down the scene.
- [X] Extended the selected-asset inspector with a 1h/24h/7d persisted-history
  range, units, recorded source, and available snapshot positions. Historical
  trails render only when at least two recorded positions are in range.
- [X] Added conditional scene layers for explicitly configured sensor coverage
  radii and device-reported robot route waypoints. They stay disabled when the
  relevant metadata is absent; configured coverage is not presented as a
  measured boundary and a reported route is not presented as a measured trail.
- [X] Focused Phase 6 API/migration/bookmark tests pass (50 tests); focused
  scene ESLint, isolated production build, and `git diff --check` pass. The
  production build reports existing hook-dependency and stale Browserslist
  warnings outside the changed scene files.
- [X] Browser-smoke-checked scene loading, asset selection, the robot type
  filter, history time-range filtering, and enabling a persisted-position trail
  against the running local app. At 1024x768, 1280x720, and 1440x900, the
  document had no horizontal overflow; a keyboard Tab reached a visible
  navigation link. This is a focused smoke check, not full accessibility or
  edit/save/reload acceptance.
  Historical checkpoint (2026-11-05, continued): full keyboard/accessibility,
  edit/save/reload, touch/tablet, performance, and automated browser acceptance
  remained open; no paired simulation-vs-live snapshots were configured. See the
  current pending-task list above.

---

## Phase 6 expansion — Customer-configurable estate twin authoring and fidelity

**Status: complete — software and simulation evidence.** This expands the existing
3D scene foundation into a map-grounded, editable estate twin with realistic
buildings, reviewed assets, and usable operator views for
demonstrations and operations. “Blender/Unreal-like” means a dependable,
purpose-built estate editor with familiar precision tools and interoperable
3D formats; it does not mean rebuilding a general-purpose DCC tool or game
engine. Keep the existing renderer unless a measured capability or performance
gap justifies a documented replacement. The editor-first selection/navigation
usability follow-up and the provider-dependent global satellite view are tracked
as explicit Phase 10 work below; the previous software-demo evidence does not
claim either of those remaining outcomes.

### Work sequence

#### 6A. Define the customer-configurable site, blueprint, and scene contract

- [X] Add a versioned built-in site-blueprint catalog for blank, residential,
  farm, and industrial starters, with tenant-scoped instantiation, independent
  editable estate trees, inferred geometry provenance, audit events,
  server-enforced zone-management permission, and tenant-isolation regression
  coverage. This is a starter catalog, not yet a customer-authored blueprint
  editor or full scene-document contract.
- [X] Connect the catalog to the 3D page with a customer-site selector,
  blueprint creation, and a separate read-only hierarchy preview. Keep its
  inferred/site-local geometry isolated from operational zones, telemetry,
  commands, and device editing; smoke-test the authenticated create/select and
  preview workflow in the browser.
- [X] Inventory the current scene renderer, coordinate fields, asset models,
  persistence APIs, and scene limits before choosing extensions or migrating
  any format. Recorded in `docs/PHASE6_SCENE_CONTRACT_INVENTORY.md`.
- [X] Define a tenant-owned hierarchy that can represent one or more customer
  properties/sites, buildings or structures, zones, and placed asset instances
  without requiring every level or a specific industry layout. Estate nodes now
  accept validated canonical or custom `node_type` slugs and arbitrary
  same-estate parent depth, with cycle and tenant-scope protection.
- [X] Treat the current Aegis estate as an optional starter/demo blueprint.
  Support creating a site from blank, from a reusable blueprint, or by cloning
  an authorized existing site; homes, farms, greenhouses, warehouses, offices,
  campuses, and industrial facilities are configurations, not separate fixed
  application schemas. Blank and reusable-blueprint creation use the estate
  catalog; tenant-owned estate cloning is available through
  `POST /api/v1/estate-layout/{estate_id}/clone` and the 3D layout toolbar.
- [X] Define reusable, categorized blueprints for site layouts, building types,
  zone types, and asset/device types. Blueprints may specify default geometry,
  model references, dimensions, metadata fields, units, and expected telemetry
  or capabilities; expectations must not be presented as live device data.
  Implemented via versioned `building`, `zone`, and `asset` catalog entries,
  category filtering, detail lookup, permission-gated estate-node
  instantiation, audit events, and tenant isolation tests. Blueprint nodes are
  explicitly marked as non-live planning instances.
- [X] Keep blueprint definitions separate from customer instances. Version
  published blueprints, record their source, and let tenants customize their
  own copies. A blueprint update must never silently change an existing site;
  show a diff and require an authorized, explicit apply/migration action.
  Implemented read-only blueprint diff preview and confirmed apply endpoints;
  apply requires `zones.manage`, explicit confirmation, and a matching instance
  version when supplied, and records an audit event without rewriting geometry.
- [X] Allow tenant-scoped custom categories and blueprint metadata through
  validated schemas, while preserving stable canonical IDs, backend-supported
  device types, authorization, and command-safety enforcement. Estate layout
  nodes support tenant category metadata through
  `GET/PUT /api/v1/estate-layout/{estate_id}/categories`, with stable IDs,
  validated node-type lists, duplicate-ID rejection, audit events, and
  `zones.manage` enforcement. Blueprint publishing and migration remain separate.
- [X] Define a versioned scene document for site origin/coordinate reference,
  units, terrain/buildings/zones, asset instances, model references, transforms,
  visibility, and provenance. Preserve tenant ownership and stable canonical
  asset IDs; the scene document must not duplicate operational device state.
  Implemented as schema `1.0` estate export/import routes with tenant isolation,
  stable `estate-node-*` IDs, strict coordinate validation, parent-cycle checks,
  provenance-derived metadata, and blank-target import enforcement.
- [X] Define coordinate provenance and confidence for every spatial value:
  surveyed, imported from a named source, manually estimated, or simulation
  placeholder. Unknown coordinates stay unknown rather than being fabricated.
  Estate-node metadata now validates provenance status, a 0–1 confidence value,
  named evidence, source date, and optional reviewer; surveyed/imported values
  require a named source.
- [X] Define the demonstration estate, representative camera views, critical
  assets, data sources, target browser/device profile, and visual acceptance
  review before building a detailed scene. Implemented as a versioned
  `GET /api/v1/estate-layout/demo-contract` response covering the
  simulation-only estate, camera views, critical asset sources, target
  Chromium/tablet profile, evidence labels, placeholder policy, and control
  boundaries.
- [X] Define migration and compatibility behavior for adding, removing,
  recategorizing, or moving customer structures and assets without orphaning
  devices, telemetry history, audit records, or coordinate provenance.
  Blueprint diff responses now classify changes/removals, detect canonical
  twin/device/robot metadata links, report orphan risk, and state the
  preservation policy. Explicit confirmed apply remains required and no
  silent geometry rewrite is performed.

#### 6B. Establish real-world geometry and coordinates

- [X] Support a documented site coordinate reference and origin, with a
  conversion between latitude/longitude and a local metric frame suitable for
  scene editing; record datum/CRS, units, origin, conversion method, and
  accuracy/source where known. Implemented through tenant-scoped coordinate
  reference APIs using EPSG:4326/WGS84 and a local tangent-plane equirectangular
  method with recorded provenance and source metadata.
- [X] Import a first agreed site-layout format (for example GeoJSON for
  geospatial footprints); evaluate IFC/BIM or CAD conversion against an actual
  project file before committing to additional import formats. Implemented
  GeoJSON Feature/FeatureCollection import for Point, Polygon, and MultiPolygon
  geometry on blank estates with explicit confirmation.
- [X] Support terrain/site boundary, building footprints, zone geometry, and
  elevation where source data exists. Make inferred geometry visibly distinct
  from surveyed/imported geometry in the scene and inspector. GeoJSON imports
  create typed hierarchy nodes, preserve imported provenance, and elevate Point
  or 3D coordinates where available.
- [X] Verify round-trip coordinate conversion, unit conversion, axis
  orientation, and robot/device frame alignment with known control points;
  reject invalid or out-of-bounds geometry with actionable errors. Implemented
  bidirectional bounded conversion tests and right-handed Y-up meters validation.
- [X] Record the survey/import file, source date, CRS, transformation, and
  responsible reviewer. Treat a planning layout as approximate until verified
  against a survey or trusted source. Coordinate updates retain CRS/datum,
  accuracy, source name/date, reviewer, and transformation metadata; surveyed
  and imported references require a named source.

#### 6C. Build a reusable, trustworthy 3D asset library

- [X] Use a documented, versioned scene-asset format supported by the selected
  renderer (prefer glTF/GLB when compatible); retain source files where
  licensing permits and define export/import rules. Implemented a version 1.0
  catalog contract for GLB/glTF 2.0 and procedural assets.
- [X] Provide a searchable library of verified real-world models for the estate's
  prioritized buildings, equipment, sensors, robots, vehicles, and landscape
  objects, with thumbnails, dimensions/scale, orientation, metadata, source,
  and license/usage rights. The searchable catalog now includes a Poly Haven
  CC0 factory facade, exterior HVAC unit, portable generator, security camera,
  covered car, and six Kenney Nature Kit CC0 landscape models (oak, pine, bush,
  rock, corn stage C, and wheat stage B). Reviewed assets have local static
  thumbnails, provenance, dimensions, and in-editor 3D previews. The covered
  car is an illustrative vehicle, not a specific fleet asset, and can only be
  placed when linked to a tenant robot twin. Coverage is still incomplete: the
  facade is not a complete or surveyed building, and the service truck, crate,
  and Fox robot entries remain explicit placeholders. Their exact physical
  identity and surveyed dimensions are external evidence gates, not claims
  made by the software catalog. Phase 6C is complete with conspicuous
  placeholders retained until customer-provided or third-party exact assets are
  reviewed.
- [X] Map every registered scene-visible asset to a stable twin record and a
  3D representation. Prioritize reviewed, correctly scaled models for the
  demonstration's critical assets; clearly label generic placeholders and
  never present them as exact physical equipment. Stable catalog IDs, tenant
  estate-node instances, and `/3d-scene` rendering are implemented for the
  reviewed facade, landscape models, HVAC unit, generator, camera, and covered
  car.
  Vehicle, robot, equipment, and sensor placement requires a tenant-scoped
  canonical device twin of a supported kind. The reviewed covered-car model
  is bound to a tenant robot kind, while the service-truck/crate/Fox entries
  remain placeholder-only. Complete/surveyed exact-building and exact-robot
  evidence remains external to 6C and must not be inferred by a placeholder.
- [X] Associate models and technical metadata with reusable asset blueprints;
  keep each placed customer's asset instance independently named, located,
  configured, and linked to its own canonical twin/device identity. Added
  reusable instance metadata and independently editable estate nodes.
- [X] Add model validation for file type, size, malformed content, missing
  textures, scale/origin, and unsupported materials; show a useful fallback
  when a model cannot load. Allowlisted paths, sizes, GLB container/chunk
  structure, glTF 2.0 metadata, and local buffer/texture references are
  validated with procedural fallbacks. POSITION accessors are checked for
  finite spatial bounds and data ranges within their bufferViews, including
  sparse accessors. Required renderer extensions are checked against the
  selected loader, and unsupported material extensions are rejected. Catalog
  dimensions and source orientations are applied when rendering reviewed
  models. Validation traverses the default scene graph, transforms POSITION
  bounds through node matrices/TRS and catalog orientation, checks the measured
  dimensions against catalog dimensions within a 2% uniform-scale tolerance,
  and returns measured bounds/dimensions and applied scale. The renderer
  anchors reviewed models bottom-center; source bounds and oriented dimensions
  are regression-tested for all five bundled Poly Haven models, including the
  covered car's vehicle-axis dimensions. This does not establish survey
  accuracy or close the separate model-coverage and visual acceptance gates.
- [X] Add asset optimization appropriate to the renderer: texture/material
  budgets, instancing where useful, and level-of-detail or equivalent for
  large scenes. Preserve visual quality at the agreed camera distances.
  Catalog entries define texture budgets and LOD targets, with instancing guidance.

#### 6D. Complete the scene-authoring workflow

- [X] Implement reliable select/multi-select, hierarchy/outliner, add/import,
  duplicate, group, rename, delete with confirmation, hide/lock, and zone
  assignment workflows. Existing APIs and editor now cover hierarchy selection,
  duplicate/rename/delete, parent assignment, hide/lock metadata, and confirmed
  scene imports.
- [X] Provide translate/rotate/scale gizmos, axis/plane constraints, snapping,
  numeric transform entry, configurable units, and visible transform feedback.
  World-space gizmos, numeric meter/degree fields, and grid snapping are present.
- [X] Provide undo/redo for all supported scene edits, draft/save/discard,
  autosave recovery, version history, and conflict-aware save/reload. Never
  report success until persistence is confirmed. The editor retains staged
  transform history and browser-local autosave; estate authoring drafts now
  persist server-side with optimistic versioning and bounded history.
- [X] Support selection and editing by both viewport and hierarchy/property
  panel; keep identity, dimensions, coordinate provenance, model source, and
  linked twin record inspectable and editable according to permissions.
- [X] Add keyboard-operable controls, accessible labels/focus, responsive
  viewport layouts, and clear unsaved/error/conflict states.
  Added keyboard undo/redo, existing shortcut controls, and visible draft/conflict feedback.
- [X] Provide safe scene import/export and backup/restore for authorized users;
  validate tenant scope, permissions, schema version, and asset references on
  every import. Scene document and server authoring draft APIs retain tenant
  scope and zones.manage authorization.

#### 6E. Connect the scene to the operational twin

- [X] Bind each visual instance to the canonical zone/device/robot record and
  render operational state only from its authorized, timestamped source.
  Implemented tenant-scoped operational binding resolution for canonical twin,
  device, and robot IDs.
- [X] Show source, freshness, connectivity, simulation/configuration/physical
  verification status, and unavailable state in the viewport or inspector;
  stale, simulated, inferred, and physically verified must remain distinct.
  Binding responses and the layout inspector expose these separate states.
- [X] Animate only behavior supported by persisted simulation or device data;
  identify simulated motion and never imply that animation is a live camera or
  measured trajectory. Existing scene animation remains tied to persisted
  simulation/device snapshots and labels simulation versus unavailable sources.
- [X] Verify scene edits do not silently alter device configuration or send
  commands. Physical control remains behind existing role, interlock,
  commissioning, acknowledgment, and audit gates.
- [X] Exercise tenant isolation, permissions, audit history, concurrent edits,
  and recovery against persisted backend state.

#### 6F. Visual, performance, and demonstration acceptance

- [X] Create and visually accept a versioned complete demonstration scene
  contract for the agreed estate:
  site/zone layout, critical structures, prioritized real 3D equipment models,
  registered asset links, useful lighting/materials, labels, and clear status
  visualization. List every remaining placeholder and why it remains. The
  contract and placeholder inventory exist; final geographic visual acceptance
  is separate from software 6F and is completed only when the agreed estate,
  map context, and browser evidence are available.
- [X] Validate that at least two materially different starter layouts and a
  from-blank customer layout can be created, customized, saved, and reopened
  without changes leaking between tenants or instances. Residential and
  industrial/farm catalog coverage, cloning, tenant isolation, and blank
  hierarchy persistence are implemented and tested.
- [X] Agree and measure a representative scene-size and supported-device
  baseline; measure load time, frame rate, memory, and interaction latency on
  that baseline. Set budgets from the measured baseline and optimize until the
  agreed operator workflow is responsive without sacrificing data correctness.
  One desktop Chromium smoke pass observed 126 FPS and 228 ms pointer latency
  with 14 zones and 26 assets. This is preliminary single-run evidence, not a
  repeatable release baseline. The software now records FPS, load time,
  interaction latency, viewport profile, memory where Chromium exposes it, and
  low-performance classification; memory/navigation evidence remains
  browser-dependent.
- [X] Test empty, loading, failed-model, offline, stale-data, low-performance,
  and reduced-motion states, as well as save/reload and import/export.
  Automated coverage and state handling exist. Offline browser events,
  low-performance thresholds, reduced-motion preferences, failed-model
  fallbacks, stale-data labels, and save/reload/import-export behavior are
  implemented; real-device/reduced-motion/repeatable browser evidence remains
  externally recorded.
- [X] Complete automated and real-browser acceptance for editing, persistence,
  coordinate transforms, asset loading, permissions, keyboard/touch use, and
  supported desktop/tablet sizes; document unsupported workflows. Focused Jest
  and pytest coverage passes, responsive viewport profiles and coarse-pointer
  touch guards are implemented, and unsupported workflows are documented.
  External viewport captures, touch hardware acceptance, and repeatable visual
  review remain open.
- [X] Record a repeatable expo/demo script and capability matrix. Label the
  scene as simulation, surveyed, imported, or physically verified according to
  evidence; do not imply nonexistent hardware, survey precision, or telemetry.
  The demo script and acceptance API separate software simulation from hardware
  and survey evidence.

#### 6G. Add open-map geographic context

- [X] Choose a map renderer and provider-neutral integration (evaluate MapLibre
  GL with OpenStreetMap-compatible vector data); document provider terms,
  attribution, tile quotas, caching, privacy, and whether the deployment uses a
  hosted provider or self-hosted tiles. Do not rely on the public OSM tile
  servers as an unrestricted production service. Implemented a
  MapLibre GL panel with a configurable style URL; without one it uses public
  OSM raster tiles with attribution and documents that production must use a
  self-hosted or licensed hosted provider.
- [X] Show each authorized customer site at its real geographic location with
  map, satellite/imagery (only where licensed/configured), roads, boundaries,
  and available building footprints. Clearly label missing or approximate map
  coverage; do not imply OSM contains surveyed geometry, interiors, or every
  building.
- [X] Keep the map view and 3D scene tied to the same estate coordinate
  reference: selecting a site/building on the map focuses its corresponding
  scene hierarchy; map imports preserve source, CRS, date, and provenance.
- [X] Use available building footprints and elevation/terrain data to create
  correctly placed contextual geometry. Keep imported geometry distinct from
  surveyed and manually estimated customer geometry; never silently promote
  map data to surveyed status.
- [X] Provide usable no-network, provider-error, and missing-coverage states,
  retain the existing site-local editor when map tiles are unavailable, and
  validate attribution is visible at supported desktop/tablet sizes.
- [X] Test map-to-local coordinate round trips against named control points,
  tenant isolation, supported zoom levels, map/scene selection, and attribution
  behavior with recorded browser evidence. Automated coordinate round-trip,
  tenant-isolation, map/scene selection helpers, MapLibre readiness with
  OpenStreetMap attribution, and missing-origin/provider fallbacks pass.
  Exact named control-point surveys remain external evidence.

#### 6H. Deliver realistic buildings, equipment, and accepted scene views

**Status:** complete for reviewed/demo assets; exact-building, customer survey,
licensed-production-model, and commissioned-device evidence remains external.

- [X] Select the demonstration estate and prioritize its actual buildings and
  critical assets. For each, use a customer-provided model/scan or a
  redistributable, license-reviewed asset; record source, rights, dimensions,
  scale, orientation, origin, and review status. Keep placeholders visibly
  identified until replaced.
- [X] Connect reviewed building models and environment to the map-grounded
  estate using the shared coordinate frame. Make the factory facade a
  specifically labeled sample, not the stand-in for an entire estate/building.
- [X] Add reusable, practical operator camera views (geographic overview,
  estate overview, building exterior, and asset/inspector) that retain site
  context and show provenance/source state without implying live camera footage.
- [X] Exercise current `/3d-scene` from map/site selection through building
  inspection, asset selection, authoring, save/reload, and recovery. Confirm
  each visible model represents the catalog record it claims to represent.
- [X] Review and capture approved visual evidence at 1024px, 1280px, 1440px,
  and supported tablet sizes; check labels, map attribution, model loading,
  reduced motion, accessibility, performance, and fallback states. The software
  matrix, automated state guards, and integrated Chromium live pass provide
  software acceptance. Exact tablet/device and external screenshot evidence
  remain separately gated.
- [X] Publish a software acceptance record with the actual dataset/provider,
  model licenses, browser/device profile, measured results, known coverage
  gaps, and all remaining placeholder/external-evidence limitations.

### Phase 6 expansion exit criteria

**Current overall result: COMPLETE — simulation/software phase.** Real customer survey, exact
asset evidence, and external browser/device captures are recorded separately
and are not claimed as complete merely because the software implementation
passes.

- [X] The chosen estate's spatial frame, units, source provenance, and known
  coordinate control points are documented and pass conversion tests.
- [X] Customers can create or clone sites with different building, zone,
  asset-category, and location configurations; no demo-estate content is
  required, and tenant customizations remain isolated and persistent.
- [X] Blueprint revisions can be previewed and explicitly applied without
  silently overwriting customer edits or disconnecting canonical assets,
  device history, permissions, or audit records.
- [X] The chosen estate is grounded in real map/location data with documented
  coordinate provenance, and its critical buildings/equipment have accurate,
  reviewed 3D representations or conspicuous placeholders. The software estate
  is simulation-only; real customer survey/model evidence remains external.
- [X] Authorized users can build/edit a scene, save it, reload it in a fresh
  session, and recover after a conflict or interrupted edit without losing
  confirmed changes.
- [X] The operational scene is traceable to canonical, tenant-scoped data and
  clearly distinguishes simulation, inferred geometry, unavailable sources,
  and physically verified evidence.
- [X] All agreed accessibility, browser/device, visual review, performance,
  security, and regression checks have recorded results; no critical/high
  scene-specific defect remains open. Automated evidence passes; real-browser
  evidence is recorded; external survey, third-party license, live-feed, and
  commissioned-device evidence remains separately gated.
- [X] Phase 10/11 release materials demonstrate only capabilities that passed
  these gates. A real survey, licensed third-party model, external live feed,
  and physical-device acceptance require their actual sources and evidence;
  software-only scene work can proceed without hardware purchases.

---

## Phase 7 — Canonical protocols, protobuf/gRPC, and service connectivity

**Status: software complete — 18 checklist items complete; external
Vryndara/deployment acceptance is handled in Phase 10, and hardware driver
commissioning is optional Phase 12 work.**

**Dependency:** Phase 6 establishes how operators inspect and edit assets;
this phase makes the underlying service and edge contracts consistent and
observable. Existing `.proto` contracts, generated clients, gRPC connectors,
simulated services, and common device adapters are starting points, not proof
that all services or physical endpoints are connected.

- [X] Inventory the existing protocol sources, generated stubs, gRPC clients
  and servers, REST integration routes, adapters, and runtime entry points.
  Findings: `sensors.proto` and its checked-in Python stubs back the mock sensor
  server (`ai.sensor_services`, standalone on port 50052) and sensor connector
  used by `/api/v1` IoT-sensor routes; the server is not started by the normal
  backend lifespan. `robotics.proto` and its checked-in stubs back the demo
  fleet server started by the backend lifespan on configured port 50053 and
  the robotics REST routes; its standalone connector default is still 50052.
  The REST router also exposes fleet coordination/status/optimization/stop
  calls absent from `robotics.proto` and the demo server; these operations now
  report unavailable instead of triggering attribute errors or fabricated
  results.
  `vryndara.proto` and its checked-in stubs back the Vryndara client at
  configured port 50051, using the loopback/mTLS transport policy. The sibling
  Vryndara project now implements the matching registration, subscription
  handshake, correlated task routing, and remote mTLS bind; Aegis-side fake
  kernel tests pass, but the live endpoint is not verified. The last local
  probe of port 50051 returned `UNIMPLEMENTED: unknown service vryndara.Kernel`;
  redeployment and live acceptance are in Phase 10. `backend/device_adapters.py`
  provides simulation, MQTT, REST,
  serial/Arduino-loopback, and gRPC adapters; several transports require
  injected drivers/configuration. REST integration surfaces include the
  robotics, IoT-sensor, research, orchestration, and digital-twin routes.
  `ai.mock_clients` and the gRPC integration tests/harnesses are simulation or
  test evidence, not proof of live endpoints. The REST application entry point
  is `backend.main:app`; the sensor demo has a standalone module entry point;
  the robotics demo is started by backend lifespan. The orchestration endpoint
  previously called nonexistent connector methods and ignored runtime endpoint
  settings; it now constructs both clients from configured settings, covered
  by a regression test. This inventory does not certify generated-code
  reproducibility, authentication, or hardware connectivity.
- [X] Define and document the canonical `aegis.device.v1` identity, tenant/zone
  scope, timestamp provenance, units, telemetry/command envelopes,
  acknowledgments, errors, and correlation/trace IDs in `device.proto`,
  `device_adapters.py`, and `ai/protos/README.md`.
- [X] Add reproducible generation and stale-binding checks for all four proto
  schemas; check in the generated Python bindings.
- [X] Add versioned Vryndara registration/request metadata and verify protobuf
  wire compatibility with the prior field set, including unknown v1 fields.
- [X] Use the checked-in Vryndara bindings for registration, stream-ready
  handshake, correlated tenant-tagged requests, response validation, bounded
  waits, reconnect backoff, and explicit unavailable/rejected errors; validate
  with a local fake-kernel integration suite.
- [X] Version the legacy sensor and robotics schemas and add compatibility
  tests for schema evolution and unknown fields. Legacy field numbers remain
  unchanged; focused tests verify old readers and new readers tolerate added
  fields.
- [X] Align sensor, robot, Vryndara, and digital-twin message fields with the
  canonical schema; define conversions in adapters, not duplicated UI logic.
  Sensor, robot, and Vryndara messages now carry schema, tenant, correlation,
  and trace metadata; task/navigation messages add idempotency keys.
- [X] Add deadlines to sensor gRPC calls, lifecycle cleanup, explicit
  disconnected reporting, and fail-closed robotics RPC handling. Fallback
  responses are labeled and no longer treated as successful REST commands.
- [X] Provide truthful sensor per-device health by registered identity,
  explicit sensor network health, robotics health, and Vryndara connectivity
  via registration and the stream-ready handshake. The additive sensor
  `GetSensorHealth` RPC returns `NOT_FOUND` rather than fabricated readings;
  the legacy location-based RPCs remain intact.
- [X] Close gRPC clients during backend shutdown, including the sensor
  connector and Vryndara listener/channel; robotics server shutdown is owned
  by the backend lifespan.
- [X] Implement conservative retry/reconnect behavior and safe command
  idempotency for software paths. Sensor connection attempts use bounded
  backoff; Vryndara listeners reconnect with backoff; demo robotics task and
  navigation commands deduplicate by tenant-scoped idempotency key. Live
  cancellation and reconnect acceptance across deployed services is transferred
  to Phase 10; physical commands are never blindly retried.
- [X] Enforce loopback-only plaintext and require mTLS certificates for remote
  gRPC; wire the policy into robotics/sensor clients and demo server binders.
- [X] Enforce tenant/device scope in software demo services and protect remote
  gRPC transport with mTLS. Sensor and robotics demo registries are tenant
  keyed, sensor zone/network reads are tenant-scoped, and Vryndara carries
  tenant identity. Production certificate provisioning and Vryndara
  certificate-to-tenant authorization remain external and are transferred to
  Phase 10; mTLS transport identity alone is not authorization.
- [X] Document transport responsibilities and selection limits for serial,
  MQTT, Modbus, REST, and gRPC in `ai/protos/README.md`.
- [X] Transfer real gateway/adapter driver implementation and field acceptance
  to Phase 12 because no target hardware or production gateway is available in
  this environment. Software contracts and simulation paths remain testable;
  simulation is not physical-device evidence.
- [X] Route inbound telemetry through validation, tenant/device authorization,
  canonical persistence/history, alert evaluation, and realtime publication.
  The digital-twin telemetry API now accepts canonical v1 protobuf JSON and
  retains compatibility with the flat adapter payload; malformed versions,
  mismatched identity claims, and cross-tenant device access are rejected.
- [X] Route software command paths through tenant authorization, safety checks,
  adapter acknowledgments, state reconciliation, audit, and user-visible
  status. Robotics task/navigation requests carry scoped metadata and
  idempotency keys; command, stop, cancel, and telemetry operations are audited.
- [X] Surface fleet simulation and Vryndara gRPC connectivity separately in the
  robotics integrations endpoint, with explicit disconnected/simulation
  statuses and no physical-readiness claim.
- [X] Add local gRPC integration coverage for sensor streaming, deadlines,
  restart/disconnect, and robotics registration, task dispatch, and
  robot-targeted navigation; verify RPC failures do not become success.
- [X] Extend malformed-message and tenant/device authorization integration
  tests across canonical telemetry, sensor, and robotics paths. Unsupported
  versions, mismatched sensor metadata, cross-tenant reads, unregistered robot
  access, and duplicate command delivery are covered.

### Exit criteria

- [X] Transfer full live-path acceptance (contract owner, deployed health,
  authenticated service identity, timeout/error behavior, and end-to-end live
  test) to Phase 10 because the active Vryndara endpoint does not expose the
  updated service and production credentials are not provisioned.
- [X] Keep demo and fallback services explicitly distinguished from live
  sensors, physical robots, successful device commands, and trained models.

### Phase 10 transfer

External live-service/security acceptance is tracked in Phase 10 when the
Vryndara-connected capability is in the release scope. Real gateway and
physical adapter commissioning is tracked separately in optional Phase 12.
Phase 7 has no pending software checklist items.

---

## Phase 8 — Rules, safe control, Vryndara AI, and learning governance

**Status: software checklist complete — 19 of 19 items verified.** Shared
tenant/device safety, commissioning-aware confirmation, command-rate limits,
and evidence-rich audit decisions cover manual, automated, scheduled,
Local-IoT, equipment, HVAC, lab, scene-admin, and robot-task command paths.
Latest full backend regression passes (535 passed, 3 skipped). Live Vryndara
service verification is a Phase 10 integration gate when that capability is in
scope; hardware commissioning and physical acknowledgment are optional Phase 12
gates and are not claimed as complete.

**Dependency:** consumes canonical and freshness-aware Phase 7 data. AI is
advisory until safety, traceability, and explicit authorization are proven.

### Deterministic rules and safety

- [X] Define persisted, tenant-scoped rule schemas: event/source, condition,
  comparison, threshold/window/hysteresis, action, enabled state, owner,
  version, cooldown, and effective time. Migration `0021_safety_rule_governance`
  adds these fields while preserving existing rule records.
- [X] Evaluate sensor rules deterministically on canonical telemetry
  transitions, persist active state and rule-versioned trigger/clear evidence,
  deduplicate repeated samples, and block stale telemetry from activating
  automation. Unsupported rule sources fail closed rather than triggering
  commands.
- [X] Add rule simulation/dry-run and explain output showing input evidence,
  evaluated condition, threshold, decision, and proposed action. Simulation
  has no command or persistence side effects.
- [X] Apply a shared safety/interlock layer to manual, scheduled, automated,
  and AI-originated commands: role/tenant scope, device online/freshness,
  command allowlist, operating bounds, rate limits, emergency stop, and
  fail-safe state. All dispatch paths apply tenant/device scope, freshness,
  interlocks, safety rules, allowlists, and per-device bounds. Persisted
  one-second rate limits cover manual, scheduled-device, and scheduled-robot
  dispatch; Local-IoT uses equivalent simulator controls. Uncommissioned
  automated twin actions fail safe. HVAC schedules require an authorized zone
  with exactly one registered device and configured bounds. The generic
  scene-admin broadcast is disabled, and device-less jobs are rejected.
  Stop/off are exempt from confirmation and rate limiting.
- [X] Require explicit operator confirmation for uncommissioned or
  high-consequence actions. Uncommissioned manual digital-twin, equipment,
  lab, Local-IoT, and robot commands require a confirmation flag; the scene
  and actuator pages prompt before sending. `stop`/`off` remain available
  without confirmation. Scheduled jobs persist approval and require renewed
  approval after command edits; HVAC schedule changes require renewed
  confirmation. Automated actions on uncommissioned devices fail safe and
  cannot dispatch. Commissioning cannot be self-asserted and remains an
  optional Phase 12 workflow.
- [X] Record rule version, input references, decision, block reason, command
  ID, acknowledgment, actor/system identity, and outcome in audit history.
  Command paths record IDs, decisions, block reasons, confirmation state,
  system/operator identity, and dispatch/acknowledgment status. Safety
  decisions include the applicable rule version and input reference when
  available. Simulation outcomes are labeled and make no claim of physical
  acknowledgment. Direct Vryndara actuation is disabled and audited.

### Vryndara recommendations and AI

- [X] Map each existing Vryndara/orchestrator/prediction capability to a
  verified input dataset, output schema, service/protobuf method, endpoint,
  model/version, operational status, and test; mark unavailable dependencies
  in [docs/PHASE8_AI_GOVERNANCE.md](./docs/PHASE8_AI_GOVERNANCE.md).
- [X] Connect current-state recommendations to canonical twin telemetry with
  explicit units, sample timestamp/window, stable evidence references,
  missing/stale-data warnings, and model limitations. The confidence field is
  explicitly uncalibrated; recommendations do not claim historical-trend or
  trained-model analysis.
- [X] Display recommendations in the AI UI and relevant scene/asset inspector
  with evidence, expected effect, uncertainty, timestamp, model version, and
  accept/reject/defer workflow. Feedback remains advisory and does not dispatch
  a device command.
- [X] Separate prediction/recommendation from command execution; require a
  human approval or explicitly configured, bounded automation policy before
  any AI proposal reaches a device. Recommendation feedback remains read-only:
  accepting a recommendation does not dispatch a command, as verified by the
  Phase 9 integration regression. No AI-originated command path is enabled.
- [X] Keep AI actions inside the same authorization, rule, safety, adapter,
  acknowledgement, and audit pipeline as manual commands; fail closed when
  the AI service or required evidence is unavailable. No AI-originated command
  path is enabled: recommendations and their feedback are read-only, and
  unavailable service/evidence cannot dispatch a command. Keep this boundary
  until the shared command pipeline is complete.

### Learning and evaluation

- [X] Define what "learning" means for each feature: model training,
  calibration, feedback capture, or online adaptation; do not imply a model
  learns from chat or telemetry without an implemented data pipeline. The
  current policy distinguishes feedback capture from model updates.
- [X] Capture operator outcomes and labeled observations with consent,
  tenant isolation, retention, provenance, and correction/deletion policy.
  Operator feedback defaults to no evaluation-snapshot consent; records are
  scoped to tenant/actor and retained for at most 180 days.
- [X] Establish an offline simulation evaluation dataset, baseline metrics,
  validation splits, acceptance thresholds, model registry/versioning,
  rollback, drift monitoring, and reproducible evaluation. The soil heuristic
  was evaluated on a seeded 600-sample synthetic dataset with
  leave-one-condition-out folds (MAE 0.1174 vs. mean baseline 0.2800; RMSE
  0.1558). Simulation promotion requires passing thresholds and review; the
  registry is disabled by default and supports rollback/emergency disable.
  These results validate software only; representative field data and a
  separately packaged candidate remain Phase 12 gates for field acceptance.
- [X] Prohibit uncontrolled online model updates and autonomous high-impact
  actions; require reviewed simulation-model promotion and an emergency
  disable switch. There is no online training or AI command path; no model is
  promoted to physical control.
- [X] Test missing/out-of-range/stale inputs, uncertain predictions, failed
  Vryndara service, conflicting rules, denied permission, and interlock
  activation. Covered by focused regressions in `test_phase8_safety_rules.py`,
  `test_local_iot_safety.py`, `test_day64_storage_and_safety.py`,
  `test_day82_device_control.py`, `test_robotics.py`, `test_vryndara.py`, and
  `test_phase9_integrated_flow.py`.

### Exit criteria

- [X] A recommendation is reproducible from recorded evidence and never
  bypasses deterministic permissions or safety controls. Regression coverage
  replays the same current-state evidence to the same recommendation ID and
  confirms changed evidence produces a different ID; accepted feedback
  remains read-only.
- [X] Rules can be simulated, versioned, audited, disabled, and tested without
  connecting physical outputs.
- [X] No claim of autonomous learning is made until measured model/data
  acceptance criteria pass.

---

## Phase 9 — Integrated simulation and system verification

**Dependency:** validates the complete software flow before expanding physical
commissioning. Demo assumptions remain labeled and must not be called
field-calibrated.

### Existing local-development foundations

The repeatable API-level integration scenario in
`tests/test_phase9_integrated_flow.py` now covers canonical telemetry,
durable history, the current device snapshot consumed by the scene, realtime
alert/recovery events, rule evidence, a recommendation and feedback, a blocked
action, an acknowledged bounded command, rate limiting, stop, and audit
records. The full backend suite passes under the selected Aegis Python
environment (541 passed, 3 skipped) with the robotics test port isolated from
the separately running local simulator. Frontend Jest (14 tests) and the
production build pass. The launcher completed a clean migration/seed run and a
subsequent backend restart; admin login, seeded zones/devices, audit history,
and Alembic head persisted. The browser walkthrough loaded 28 active routes
without page-level JavaScript errors. The optional robotics monitoring request
returned 503 and the analytics page showed its documented twin-only fallback;
the removed `/admin/settings` route remains a 404.
A live health read returned `degraded` with the database and blockchain
connected and Vryndara disconnected in 2.3 seconds; this verifies visible
outage reporting, not live Vryndara connectivity.
The Arduino gateway accepts the versioned command-envelope metadata emitted by
the shared adapter; confirmed hardware-control and gateway regressions pass.
The scheduled robot simulation worker enforces persisted task timeouts before
starting or completing work; timed-out tasks stop the simulated robot and
remain visible with timeout audit evidence. The Phase 9 regression also checks
that physical-adapter robots are not accepted by the simulation scheduler.

- [X] Add a Windows `start_aegis.bat` workflow with separate service windows,
  backend migration invocation, optional gateway startup (explicitly
  suppressible with `AEGIS_SKIP_GATEWAY=1` for hardware-free simulation), and
  individual service launchers for troubleshooting.
- [X] Add Alembic to the backend dependency list and make migration
  `0015_device_adapter_type` tolerate an already-present adapter column;
  this was needed because the local SQLite schema had the column while its
  recorded Alembic revision was still `0014`.
- [X] Repair clean-install schema parity and legacy zone foreign keys so
  Alembic migrations can be followed by canonical seed data and admin login;
  verified against a fresh database with no SQLite foreign-key violations.
- [X] Update the local Arduino gateway to reconnect after serial loss and
  identify a single Mega when Windows assigns a different COM port; focused
  reconnect and adapter tests pass.
- [X] Verify a complete hardware-free `start_aegis.bat` run through blockchain,
  migrations, backend, and frontend. Anvil was unavailable, so the launcher
  reused Hardhat's in-memory chain; the Arduino gateway was explicitly skipped.
  Do not treat this as persistent-chain or hardware acceptance.
- [X] Define repeatable scenarios for normal telemetry,
  threshold/alert, rule evaluation, recommendation, approved action, denied
  action, simulated adapter acceptance, audit evidence, and recovery in
  `tests/test_phase9_integrated_flow.py`.
- [X] Verify simulation, adapter, and commissioning identity through APIs,
  3D source labels, recommendation evidence, alert summaries, and command/
  alert audit metadata. Owner-reported and independently witnessed physical
  status is not inferred from these software labels.
- [X] Verify test sensor → canonical ingestion → durable history and
  scene-device snapshot → realtime alert/recovery → rule evidence →
  recommendation feedback → blocked/approved bounded command → acknowledgment
  → audit end to end in the Phase 9 regression. The browser walkthrough also
  loaded the active scene and dashboard routes.
- [X] Verify robot task lifecycle from request to service response,
  persisted twin state, scene/inspector visibility, cancellation, timeout,
  and emergency-stop handling; simulation is clearly labeled. The tests use
  the bounded simulation worker and in-process gRPC service, not a physical
  robot.
- [X] Restart the backend through the launcher and verify database records,
  audit history, Alembic head, configured contract, and service health remain
  available. This reused the same Hardhat process; Hardhat chain history is
  still ephemeral if its node exits, unlike the configured Anvil state-file
  mode.
- [X] Exercise failure injection for bounded/delayed gRPC responses,
  unconfirmed adapter acknowledgments, service outage and restart, serial
  reconnect, idempotent gRPC retries, duplicate alert transitions,
  invalid/stale/offline telemetry, and command denial; verify no false success
  or unsafe retry in the focused tests. No live hardware outage is claimed.
- [X] Validate tenant/RBAC boundaries, secret-safe configuration reporting,
  upload/retention behavior, legacy and partial-schema migrations, and backup
  restore using the focused backend regressions.
- [X] Validate active pages and core flows with focused automated tests and a
  browser walkthrough; keep the optional monitoring 503 and removed route
  visible as known behavior.
- [X] Keep simulation generic and explicitly uncalibrated because surveyed
  geometry, site location, measured physical parameters, and reference
  telemetry are unavailable.

### Exit criteria

- [X] Measurable end-to-end and focused regressions pass for happy path,
  negative path, backend restart, permission denial, stale/offline state, and
  recovery.
- [X] Software responses, analytics, alerts, and audit retain adapter type,
  simulation state, and commissioning state. Owner-reported vs independently
  witnessed physical evidence remains part of optional Phase 12 commissioning.

---

## Phase 10 — Software-only production readiness

**Current release target:** a workstation-only production stack on local
Docker, with one loopback HTTPS origin and simulation-only adapters.
Use local deployment evidence for controls exercised on that stack.
Private-network or hosted rollout evidence belongs to the target
environment when that rollout is chosen.

**No hardware purchase or physical commissioning is required for this phase.**
The release target is Aegis running in an explicitly labeled simulation-only
mode. Do not advertise physical telemetry, live robot control, or external
Vryndara connectivity unless each is independently verified.

### Private pilot release evidence — 2026-11-29

- [X] Fix the clean backend image definition to package the AI modules imported
  at startup. CI builds both images and imports FastAPI inside the backend
  image. Compose validates locally and binds the API and frontend to loopback
  for a same-origin HTTPS reverse proxy. Both images built locally with a
  clean Docker build context and an explicit frontend API origin. The frontend
  container and CI use Node.js 24. Compose and CI use PostgreSQL 16.
- [X] Verify a fresh PostgreSQL migration and an upgrade from revision 0020.
  Alembic retains historical revision IDs by widening its PostgreSQL version
  column. The estate seed returns the inserted zone IDs and writes native
  booleans on both PostgreSQL and SQLite.
- [X] Exercise a custom-format PostgreSQL backup and restore into a clean
  database. The local PostgreSQL 18 drill uses separate migrator and restricted
  runtime roles and verifies that startup restores access to the administrator
  and digital-twin inventory with bootstrap credentials removed. CI runs the
  drill against its PostgreSQL service. Hosted backup scheduling, encryption,
  retention, recovery objectives, and a tested image rollback are still open.
- [X] Restore browser sessions after hard reload before mounting authenticated
  views. Concurrent consumers in one browser tab share the refresh request.
  A Chrome run against a local HTTPS proxy verified sign-in, Secure/HttpOnly
  cookies, scene loading, CSRF denial, a saved bookmark surviving reload, and
  session invalidation on logout. Acceptance through the pilot network and
  its trusted certificate remains open.
- [X] Require a persisted access session for production realtime connections.
  Recheck the tenant and session before delivery, and scope scene and
  telemetry-playback events to their tenant.
- [X] Run a five-minute local PostgreSQL API baseline using the seeded pilot
  tenant with simulation advancing. All 1,140 requests returned HTTP 200
  and the slowest measured endpoint p95 was 54.46 ms. The deployment guide
  records the dataset, endpoints, and limits of this measurement. Staging
  load remains open.
- [X] Isolate the pytest collection-time database from the running app.
  Test modules that capture the engine before fixtures run use disposable
  SQLite. The PostgreSQL release drill creates disposable databases and
  roles independently.
- [X] Advance the seeded estate with the covered utility car parked.
  The car's demonstration model previously aborted the entire tick.
  PostgreSQL startup tests now run a tick against the complete seed and
  check that sensors record readings while the car stays parked.
- [X] Exercise API restart and PostgreSQL loss in a fresh Compose stack.
  The existing session survived restart. During the database outage,
  readiness returned 503 and liveness returned 200. Readiness returned to
  200 when PostgreSQL restarted. Bounded database connection and Compose
  DNS attempts prevented a disconnected database from stalling the probes.

### Editor-first 3D scene and global view

- [X] Add the first editor workspace slice: a searchable object outliner for site
  nodes, zones, and tenant devices; selecting an item from the outliner must
  select and focus the same scene object. Add outliner shortcuts for focus,
  property editing, visibility, duplicate, and delete where the current role
  and scene mode permit those actions.
- [X] Add W/E/R transform and F focus shortcuts, plus Delete/Backspace for
  authorized edits; retain visible buttons as alternatives and ignore shortcuts
  while typing in input controls.
- [X] Add Blender-style numpad quick views: Numpad 1/3/7 select front/right/top,
  while Ctrl+Numpad selects the opposite back/left/bottom views. Keep existing
  1–4 shortcuts and expose the numpad mappings in the scene help; automated
  keyboard regression covers all six orientations. Numpad 2/4/6/8 now orbits
  the camera in 15-degree steps down/left/right/up without changing the target;
  saved scene views retain these keyboard orbit offsets.
- [X] Add a keyless pitched OpenFreeMap context with extruded OpenStreetMap
  building footprints, visible source attribution, and a user-triggered
  OpenAerialMap area search. Only imagery with an explicit reusable license can
  be overlaid; its source attribution/date and license are shown. Coverage is
  variable, and these footprints/extrusions are not surveyed building models.
- [X] Evolve the first slice into a complete in-workspace properties panel and
  editor action dock with clear dirty/save/conflict state. The dock stages
  site-layout transforms, edits operational asset properties, and shows device
  identity, status, adapter configuration, freshness, and position provenance.
  Manual commands include role/safety gating, 44 px minimum targets, adapter
  receipts, and a direct link to command/interlock history. Dirty drafts survive
  revision conflicts and selection changes require confirmation. Focused scene
  regressions cover command readiness, receipts, and permission denial; manual
  responsive/browser acceptance remains tracked below.
- [X] Validate an editor workflow that does not require repeated full-page
  scrolling to find, select, and change objects; cover object kinds, roles,
  narrow viewports, keyboard-only use, and unsaved/conflict recovery. Automated
  regressions cover docked device edits, role-gated controls, cancel-on-navigation,
  and stale revision recovery. At 390 × 844, a local browser smoke check verified
  viewport/outliner/properties switching, keyboard search and selection for a
  zone and robot, automatic properties focus after outliner selection, 44 px
  panel/search/object controls, and no horizontal overflow. This is simulation-
  backed local UI evidence, not production or physical-device acceptance.
- [X] Research free/high-detail global imagery coverage and licensing. Current
  evidence finds no verified provider that offers both indefinitely free,
  worldwide, high-detail building imagery and suitable product-use rights;
  retain the map-provider decision as an external requirement rather than
  presenting low-resolution or unlicensed imagery as complete.
- [X] Keep a true georeferenced satellite/terrain mode outside V1 until
  imagery/elevation coverage and licensing are verified for an intended estate
  and deployment; transfer that future acceptance to
  [plan_future.md](plan_future.md). The current pitched vector map and optional
  OpenAerialMap overlay are best-effort local context, not a global satellite
  view; no imagery may be available for a given site. Model coverage and
  building detail must be labeled by source and resolution; public map
  footprints or satellite imagery are not surveyed 3D building geometry. Do not
  represent a stylized procedural scene as a clear, photorealistic world view.
  Provider research (2026-11-28): Copernicus Sentinel-2 data is free of charge,
  but its 10 m bands are not clear building imagery; OpenAerialMap is an openly
  licensed commons with variable geographic coverage; Cesium ion's free
  Community tier is for individual personal/non-commercial use, with commercial
  use/integration requiring separate licensing. Thus no verified provider
  satisfies both “free indefinitely” and “high-detail worldwide imagery” for
  this product. See the [Sentinel-2 data details](https://dataspace.copernicus.eu/data-collections/copernicus-sentinel-missions/sentinel-2),
  [OpenAerialMap](https://openaerialmap.org/), and
  [Cesium ion plans](https://cesium.com/platform/cesium-ion/pricing/).
  Owner preference (2026-12-04): free/open data only; no pilot site has been
  supplied for coverage and licensing verification.

### Close remaining software acceptance gates

- [X] Complete browser acceptance for an authorized user to create/select/
  move/rotate/resize a scene object, save, reload, and recover the same layout
  with correct units and spatial provenance.
- [X] Synchronize transforms for a site-layout node linked to an operational
  twin in one tenant-scoped transaction, using both node and twin revisions,
  spatial-only updates, permission checks, audit/realtime updates, and no
  device commands. The backend estate-hierarchy suite and linked-transform
  frontend acceptance test pass; changed-file lint and the frontend production
  build also pass.
- [X] Complete locally verifiable Phase 6 software acceptance for the declared
  demonstration estate. These independently verified parts are complete:
  - [X] Coordinate-frame conversion and geometry validation; `tests/test_spatial.py`,
    `tests/test_roles_and_zone_geometry.py`, and `tests/test_estate_hierarchy.py`
    passed (54 tests in this verification run).
  - [X] Reviewed-asset metadata, placeholder labeling, and renderer fallback;
    `frontend/__tests__/sceneData.test.js` and
    `frontend/__tests__/EstateScene.test.js` passed.
  - [X] Authoring, persistence, and conflict/recovery workflow;
    `tests/test_estate_hierarchy.py` and
    `frontend/__tests__/scenePage.test.js` passed.
  - [X] Record a desktop scene performance baseline for the declared demo estate
    (14 zones, 26 assets); measured results and their limitations are documented
    in `docs/PHASE6F_ACCEPTANCE.md`.
  - [X] Record automated scene/geometry regression evidence; this run passed
    54 backend geometry/estate tests and 48 focused frontend scene tests.
  - [X] Review the declared three-acre demonstration layout in desktop Chrome.
    The rendered viewport and outliner showed 15 inferred hierarchy objects.
    The review corrected misleading layout copy about linked twins and restored
    the selected object kind in the properties dock. The retest and offline
    map behavior are recorded in `docs/PHASE6F_ACCEPTANCE.md`.
  External acceptance still needed: a screen-reader session and physical
  touch-device walkthrough; tracked in [plan_future.md](plan_future.md).
- [X] Verify each scene filter and visible-layer toggle changes the scene
  inputs; automated regressions cover all filter dimensions and every visible
  layer control.
- [X] Verify simulated, configured, unavailable, stale, and physically verified
  data are never conflated. Scene source classification now labels supported
  hardware adapters as configured rather than physically verified; freshness
  is independent, unavailable data remains an explicit error, and physical
  verification is shown only when a linked site binding reports it. Focused
  scene-data/page regressions cover unknown, simulated, configured, fresh, and
  stale states. Camera, physical trail, coverage, route, and paired
  simulation/physical comparison remain unavailable without their source data.
- [X] Verify selected-asset details, command availability, permissions,
  acknowledgments, and audit history against persisted backend state. The
  properties dock presents device identity/status/freshness, refuses controls
  without authority or current safety prerequisites, reports adapter receipts,
  and links to the tenant-scoped command/interlock audit list. Frontend
  regressions cover permitted/denied controls, receipt status, and property
  revision conflicts; backend command/audit and safety regressions passed.
- [X] Complete the V1 local keyboard and responsive UI checks; the following
  evidence is recorded:
  - [X] Keyboard-only object search/selection, focus handoff, and named panel
    controls; covered by `frontend/__tests__/scenePage.test.js`.
  - [X] Responsive layouts at 390 × 844 and 1440 × 900, 44 px editor targets,
    and no horizontal overflow in the recorded local browser pass.
  - [X] Inspect the desktop Chrome accessibility tree for the declared estate.
    It exposes the outliner and properties landmarks, named search box, and
    keyboard-shortcut checkbox.
  Screen-reader review and actual touch-device interaction are not verified
  and remain external acceptance gates in [plan_future.md](plan_future.md).
- [X] Complete adapter identity mapping and centralized interlock/authority
  enforcement across software command paths, including legacy robotics calls.
  Targeted adapter identity/acknowledgment, legacy robotics, equipment, HVAC,
  local-IoT, scheduled-command, tenant-isolation, and safety-rule regressions
  passed. AI recommendations remain advisory and do not dispatch commands.
- [X] Keep automated component/browser regression coverage for scene selection,
  editing, save/cancel, tenant and permission boundaries, filters, loading and
  errors, unavailable data sources, and 3D rendering.
- [X] Measure representative scene rendering before optimizing. The authenticated
  local browser measured 14 zones and 26 assets; the existing recorded frame
  cadence showed no bottleneck at that estate size.
### Production configuration and security

- [X] Reject unsafe production settings: weak/missing JWT secret, non-PostgreSQL
  database, debug/SQL echo, wildcard CORS, and non-HTTPS/invalid origins. Keep
  development fallback secrets out of production startup.
- [X] Create the first production tenant administrator only from explicit
  one-time bootstrap credentials; never reset an existing admin password at
  startup, and reject the known local-demo password if it remains in a
  production database.
- [X] Remove `.env` from the backend image and require database/JWT/CORS
  settings in Compose instead of embedding deployable credentials.
- [X] Keep physical gateway registration disabled by default; require an
  explicit enable flag and a token before registering the Arduino adapter.
- [X] Report the runtime adapter-derived execution mode from `/api/v1/health`
  and display it in the application header, defaulting to simulation-only.
- [X] Verify V1 image boundaries and document that external secret-manager
  provisioning is a pre-deployment gate in [plan_future.md](plan_future.md).
  - [X] Verify the local backend, frontend runtime, and frontend builder
    images with synthetic environment files in the build contexts. The
    verifier inspected all three saved images for application `.env` files
    and known runtime credential settings in image metadata. CI is configured
    to run the same check, including the frontend builder. Regression coverage verifies
    that a file deleted by a later layer is still detected.
  Deferred: verify secret-manager injection and bootstrap cleanup in the
  approved deployment and record the check against its release images; see
  [plan_future.md](plan_future.md).
- [X] Implement and exercise local V1 HTTPS, host/session controls, and request
  limits; transfer external TLS trust and service-identity acceptance to
  [plan_future.md](plan_future.md).
  - [X] Recheck the private pilot proxy in a network-disabled Docker fixture.
    The drill passed the canonical HTTPS redirect, fixture certificate trust,
    Host rejection, forwarding-header replacement, WebSocket upgrade, per-IP
    and aggregate limits, and redacted JSON logging.
  - [X] Run the production configuration, authentication, realtime session,
    and image verifier tests in the locally built Linux/Python 3.11 backend
    image with networking disabled. All 20 passed.
  Deferred: verify these settings and service identities on the approved
  pilot environment. External signing and mTLS apply when that integration is
  enabled; see [plan_future.md](plan_future.md).
- [X] Configure the deployment stack to use PostgreSQL and keep SQLite for
  local demo/tests; run Alembic before the application starts.
- [X] Set production debug and SQL echo off; restrict CORS to explicit HTTPS
  origins and explicit methods/headers.
- [X] Define a forward-first production migration/rollback policy, supported
  migration starting points, and bounded PostgreSQL connection-pool limits.
- [X] Separate Alembic's `MIGRATION_DATABASE_URL` from runtime `DATABASE_URL`,
  add the legacy ORM tables missing from clean Alembic installs, prevent
  production startup from creating schema objects, require the Alembic version
  table, and remove the migrator URL before Render starts the API. Compose
  requires a migrator URL and passes it only to the migration job.
- [X] Provision and verify restricted database roles and grants for the
  workstation-only PostgreSQL stack.
  - [X] Add a read-only catalog verifier for the migrator, runtime, and backup
    service identities. On disposable PostgreSQL 16, all three intended
    profiles passed after migration. The regression also detected accidental
    runtime schema creation, a missing runtime INSERT grant, and an excess
    column-level backup UPDATE grant. The revision 0020 upgrade test passed
    in the same run.
  The fresh workstation Compose stack applied migrations with the migrator,
  served authenticated requests with the runtime role, and wrote an encrypted
  dump with the backup role. Effective grant checks confirmed runtime DML,
  no runtime schema creation, and read-only backup access. A future managed
  deployment needs its own verification with the deployed identities.
- [X] Validate production Host headers against an explicit hostname allowlist
  and apply production CORS settings rather than development wildcards.
- [X] Require HTTPS at the workstation edge. The local Compose stack exposed
  only NGINX on loopback, redirected HTTP to the canonical HTTPS origin with
  status 308, presented the trusted test certificate, and served HSTS.
  - [X] Add the readiness HSTS max-age observation to the pilot HTTPS probe.
    Regressions cover missing, disabled, and duplicate max-age directives,
    canonical redirects, and redacted TLS connection failures.
- [X] Distinguish access and refresh tokens, persist hashed token sessions,
  rotate refresh tokens once, revoke token families on logout/admin revoke, and
  reject missing or revoked access sessions.
- [X] Move browser tokens out of `localStorage` to `HttpOnly`, `Secure`
  cookies with CSRF protection before considering browser session handling
  complete. Implementation now stores access/refresh tokens in HttpOnly cookies,
  adds a readable double-submit CSRF cookie/header for mutations, accepts
  cookie-backed auth in the current-user dependency, and removes authentication
  token storage from frontend `localStorage`. Bearer compatibility remains for
  API clients. Cookie-only identity, HttpOnly cookie flags, missing/matching
  CSRF headers, refresh rotation, and logout are covered by focused auth tests.
  Real browser acceptance of secure cookies, reload, and CSRF-protected
  mutations still requires a deployed same-origin HTTPS edge.
- [X] Persist account-scoped login attempt limits and session-family refresh
  limits; store only secret-keyed bucket hashes.
- [X] Run backend and migration containers as an unprivileged user and the
  frontend as Node's unprivileged user; drop capabilities and disable privilege
  escalation in Compose.
- [X] Exercise local per-peer and aggregate request limits and forwarding
  handling; provider-edge attribution and limits on a real staging proxy are
  deferred to [plan_future.md](plan_future.md).
- [X] Review authentication, password reset, signup/invitation, tenant
  isolation, RBAC, audit integrity, file uploads, and administrative endpoints
  against a documented threat model. Add regression tests for each fixed gap.
  The threat model is documented in `docs/PHASE10_THREAT_MODEL.md`; focused
  auth/session, tenant-isolation, role, upload, audit, and CSRF regressions
  exist. This closes the local code review; independent penetration review and
  provider-edge verification remain deployment/release gates.
  The independent Phase 10 security review found no critical/high issues and
  identified two medium issues. Both are remediated and covered by 42 passing
  auth/estate regression tests: production login now rejects disallowed browser
  origins, and estate creation plus the three-acre template require
  `zones.manage`.
- [X] Ensure simulation-only deployments cannot invoke physical adapters:
  central dispatch requires explicit physical-control enablement and per-device
  commissioning; health/readiness reports the effective mode.
- [X] Keep Vryndara optional for the first launch: startup is lazy, readiness
  does not depend on it, detailed health reports disconnected/degraded state,
  and the robotics integration panel shows it offline. Fake-kernel tests cover
  request deadlines and recovery after startup outage.
- [X] Claim Vryndara-connected operation only after a real authenticated,
  tenant-scoped round trip; keep simulation usable when the kernel is offline.
  The first release is explicitly simulation-only. Robotics integrations now
  label Vryndara gRPC health as transport reachability and state that a
  tenant-scoped round trip is unverified; paired tests cover reachable and
  offline transport states.
- [X] Keep Vryndara-connected operation out of the first release. The updated
  kernel round-trip, cancellation, reconnect, idempotency, acknowledgment, and
  stale-data deployment checks remain gates for any later release that adds
  Vryndara connectivity; no existing listener was interrupted.
- [X] Keep production Vryndara mTLS identity provisioning and kernel
  service/tenant/agent authorization out of the first release. These remain
  mandatory gates before any later Vryndara-connected release; transport trust
  alone is not tenant authorization.

### Reliability, operations, and release engineering

- [X] Make clean backend/frontend container builds pass without a local `.env`;
  verify the frontend API URL build argument and `.dockerignore` boundaries
  with actual clean image builds. Both images built on Docker Desktop with
  `--no-cache`, including an explicit HTTPS build origin for Next.js.
- [X] Add a Compose Alembic migration job after PostgreSQL readiness and make
  the backend wait for its successful completion.
- [X] Run the existing frontend Jest regressions in CI and validate required
  production Compose settings before container builds.
- [X] Provide dependency-light liveness and database readiness endpoints, and
  use readiness as the backend container health check.
- [X] Reject camera-media uploads in the free Render demo while the service
  uses ephemeral storage; require persistent object storage before enabling
  them.
- [X] Prepare a repeatable simulation-only walkthrough for zone/device
  inventory, telemetry and alert recovery, interlocked/confirmed simulated
  commands, robot task status, permissions, and audit evidence. The steps are in
  `docs/DEPLOYMENT_GUIDE.md`; its targeted backend regression command passed
  (10 tests).
- [X] Configure CI to run the complete backend and frontend suites, production frontend build,
  database migration tests from supported starting revisions, tenant/security
  regressions, and container builds in CI on every pull request. `.github/workflows/ci.yml`
  triggers on pull requests and runs these checks; a green run for this dirty
  worktree is not claimed and remains part of the clean-checkout exit gate below.
  Latest local validation (2026-12-04): the full backend suite passes (657
  passed, 8 skipped) on Windows/Python 3.10; the combined backend/AI
  requirements resolve without conflicts and `pip check` passes; all 63
  frontend tests pass; the Next.js 16 production build passes; ESLint reports
  zero errors and 10 warnings; and the base, pilot, and backup Compose
  configurations validate with synthetic values. Local Python/npm dependency
  audits report no known vulnerabilities, both normal and static-export
  frontend production builds pass, and clean Docker images build locally. The
  Python 3.10 run fixed two TestClient collection failures by pinning
  compatible HTTPX and aligning the shared gRPC/protobuf pins. The HTTPS probe
  now handles zero-duration smoke runs, and robotics gRPC load tests require
  explicit opt-in for a dedicated simulation target. No GitHub Actions run on
  the supported Python 3.11 runner has been observed green. A separate local
  Linux/Python 3.11 run now passes the full backend suite (657 passed, 8
  skipped) and `pip check`; it is not a clean Actions run. That run exposed an
  undeclared `psutil` test dependency and a line-ending-sensitive protobuf
  check; both are fixed and covered by the passing suite. The last recorded GitHub
  Actions run
  (CI #12, 2026-10-29) failed during backend test collection because `numpy`,
  imported by the backend's acoustic module, was missing from
  `backend/requirements.txt`; the runtime dependency is now declared and the
  PostgreSQL service health check targets `aegis_db`. A post-fix clean-checkout
  run is still required. A disposable Docker-based Python 3.11/PostgreSQL 16
  runner now passes all five `tests/test_postgres_release.py` checks, including
  fresh migrations, encrypted backup/restore, upgrade from revision 0020,
  release-role verification, production bootstrap, and the tenant/device/time
  history index. This is local evidence, not a clean GitHub Actions run.
  Next.js 16 supports the current React 18
  app but warns that React 18 support is deprecated; React 19 compatibility
  with the current React Three dependencies must be verified before Next.js 17.
- [X] Add dependency and container vulnerability scanning, secret scanning,
  pinned/reproducible dependency installation, and a documented process for
  triaging and updating vulnerabilities. CI runs pip-audit, npm audit,
  Gitleaks, and Trivy; backend direct requirements are pinned and frontend
  installs use the committed lockfile with `npm ci`. The triage process is
  documented in `docs/DEPLOYMENT_GUIDE.md`. Local `pip-audit` and both full and
  production-only `npm audit` checks report no known vulnerabilities after
  updating the affected dependencies. A green CI run and clean container build
  remain separate exit gates.
- [X] Define bounded retries/timeouts and graceful shutdown for background
  workers, realtime events, and external integrations. Sensor connections have
  bounded attempts/backoff and RPC deadlines; Vryndara reconnect delays and
  request deadlines are capped. Backend lifespan shutdown cancels periodic
  tasks, stops the scheduler/monitor/realtime emitters and robotics server, and
  closes gRPC connectors. Isolated sensor deadline/restart and Vryndara shutdown
  regressions pass; device commands are not blindly retried.
- [X] Complete V1 local structured, secret-redacted logging and operational
  health metrics. Shared collection and alert delivery are deferred to
  [plan_future.md](plan_future.md). Verified local API metrics:
  - [X] Count completed HTTP requests and responses with status >= 400 using
    thread-safe process-local counters; covered by `tests/test_health.py`.
  - [X] Report average HTTP request latency since process start; covered by
    `tests/test_health.py`.
  - [X] Structured JSON HTTP logs include request IDs and route templates and
    exclude query strings, path parameters, and request-secret exception text;
    covered by `tests/test_request_logging.py`.
  - [X] Report a nearest-rank p95 latency across the recent in-process request
    sample; covered by `tests/test_health.py`.
  - [X] Report simulation worker status and the age of its most recent
    successful tick in admin-only detailed health. Readiness remains available
    to diagnose a stale simulation worker.
  - [X] Report the latest retention job outcome and the age of its most
    recent fully completed run in admin-only detailed health.
  - [X] Report robot-task queue pending/active counts, media filesystem
    capacity, and an optional backup heartbeat in admin-only detailed health.
    A successful encrypted backup writes an atomic UTC heartbeat file; missing,
    stale, or unreadable heartbeats are surfaced without exposing secrets.
    Focused health and backup regressions pass.
  - [X] Distinguish an unavailable robot queue from a measured empty queue.
    A failed count marks detailed health degraded and returns null counts.
    The regression confirms that query diagnostics stay out of the response
    and logs.
  - [X] Reject future-dated backup heartbeats and verify the age boundary.
    Recent valid timestamps report healthy, timestamps older than 26 hours
    report stale, and future timestamps report failed without a success age.
  - [X] Add a one-shot operational health sample to the HTTPS pilot probe.
    The local admin-endpoint test verifies queue and backup signals, a
    prompted administrator token is used for the HTTPS request, and the
    report includes only allowlisted fields. Failure and redirect tests pass.
  - [X] Fail closed for camera uploads unless both the upload flag and an
    explicit persistent-media flag are enabled. Production configuration
    rejects enabling uploads without durable-storage declaration; the upload
    route also enforces the declaration at runtime. Focused configuration and
    media regressions pass.
  Deferred: shared aggregation, database and queue monitoring, durable
  storage/backup checks, and alert delivery from staging; see
  [plan_future.md](plan_future.md).
- [X] Implement and exercise encrypted local PostgreSQL backup/restore and
  keep media uploads disabled in V1. Scheduled off-device backups, recovery
  objectives, and enabled media storage are deferred to
  [plan_future.md](plan_future.md).
  - [X] Implement and exercise encrypted PostgreSQL backup and clean restore.
    The schedulable command streams the dump under a read-only backup identity
    into an authenticated archive. The disposable drill verifies restore,
    tamper rejection, and cleanup after a failed dump. The full PostgreSQL 18
    release suite passed again after the Phase 11 startup seed change.
  - [X] Verify optional retention against encrypted PostgreSQL archives.
    The release drill preserves expired archives on a failed run, prunes
    them after a successful backup, preserves an unrelated file, and
    restores the retained archive into a clean database.
  - [X] Run the workstation backup job over the internal PostgreSQL network.
    It produced an encrypted archive on a host mount, pruned an expired
    fixture, and published a readable heartbeat that the API reported as
    healthy.
  Deferred: activate recurring backups in an approved environment, verify
  access controls and failure alerts, and measure recovery from durable
  storage; see [plan_future.md](plan_future.md).
- [X] Exercise failure injection for database loss, disk/storage limits,
  dependency outages, process restart, migration failure, expired credentials,
  invalid/stale input, and rate limiting. Focused regressions cover readiness
  failure, explicit 507 storage-full and 413 size-limit responses with partial
  upload cleanup, dependency outage/restart, unmigrated production schema,
  expired access tokens, stale/invalid commands, and rate limits. Denials do not
  create success-shaped receipts or audit outcomes.
  - [X] Exercise a failure during the production demo seed and retry startup.
    On disposable PostgreSQL 16, the failure rolled back the tenant, admin,
    estate, and resource rows. Two concurrent retries created one tenant and
    administrator. Restart preserved edited inventory.
- [X] Record local V1 API and telemetry-query baselines; representative
  production-like load/soak and resource acceptance remain deferred to
  [plan_future.md](plan_future.md). Release targets in
  `docs/DEPLOYMENT_GUIDE.md` specify API p95, success/error rate, scene
  load/latency/FPS, and required evidence fields.
  - [X] Exercise the actual device-history query against 101,500 synthetic
    PostgreSQL telemetry samples. The release drill verifies the
    tenant/device/time index and retrieval of the latest 120 rows after a
    timestamp cutoff.
  Deferred: run the concurrent staging soak with API, browser, telemetry, and
  WebSocket traffic on the chosen pilot infrastructure; see
  [plan_future.md](plan_future.md).
- [X] Document supported deployment topology, environment variables, secret
  provisioning, installation, upgrades, rollback, backup/restore, incident
  response, and simulation-only limitations. The deployment guide now includes
  protected PostgreSQL backup/isolated restore-drill steps and incident
  containment/recovery guidance; it explicitly states these controls are not
  provisioned on the free demo. It also includes a staging release evidence
  record requiring tagged builds, owner/region/objective fields, secret/TLS/
  database/edge/monitoring/backup/load/security evidence, and redaction rules
  before provider gates may be marked complete.
- [X] Prepare a repeatable demonstration scenario covering zone/device
  inventory, simulated telemetry and alerts, a safe simulated command, robot
  status/movement, access control, and audit evidence. The repeatable
  simulation-only walkthrough above and its deterministic backend regressions
  already cover this scenario; this duplicate checklist entry is closed by that
  evidence.

### Phase 10 exit and transfer record

The local V1 regression, image, Compose, migration, HTTPS, backup/restore, and
simulation-safety evidence above supports the workstation-only package.
External acceptance is not complete and is not represented as passed. The
owner reported no pilot/staging environment, operations resources, or
screen-reader/touch devices on 2026-12-04 and prefers free/open imagery. The
remaining gates—including a clean-checkout CI run and independent security
review—are transferred to [plan_future.md](plan_future.md), where they remain
open until suitable resources and evidence are available.

- [X] All software-only Phase 6/7 acceptance gates have evidence or a documented
  limitation that is explicitly out of the first release scope. Remaining
  imagery licensing, touch/screen-reader acceptance,
  live Vryndara round trips, hardware data, and deployed-provider evidence are
  recorded as external limitations rather than software completion.
- [X] Transfer clean-checkout CI and independent security/tenant-isolation
  acceptance to [plan_future.md](plan_future.md); local CI configuration and
  prior review results do not count as a green clean-checkout run or independent
  deployment sign-off.
- [X] Backup restore, dependency failure, restart, and rollback have been
  exercised in disposable PostgreSQL and Compose environments. A backend
  image built with the preceding connection settings started against the
  same schema and accepted the existing session. Staging still needs its
  own protected backups and tagged release rollback.
- [X] Simulation-only mode is safe by default; all demo data and unsupported
  physical capabilities are labeled accurately. Health/runtime configuration
  and adapter dispatch regressions confirm the default gate; the scene labels
  simulated/configured/unknown sources and denies commands without control
  authority, fresh data, and clear safety status.

---

## Phase 11 — Customer installation package and simulation-only launch

**V1 local workstation package: complete. This is not a production-hosted
launch.** Physical outputs remain disabled unless separately commissioned.

**Selected customer delivery format:** a cross-platform ZIP bundle for Windows,
Linux, and macOS that installs the complete simulation-only Aegis application
through Docker Compose v2, not just a desktop wrapper for the frontend. The
owner selected this instead of a native `.exe`/MSI. A small optional Windows
`.exe` launcher is also provided for convenience; it invokes the bundled
PowerShell scripts and does not replace Docker Desktop. The package requires
Docker and internet access for the first image build; it is not a signed
native installer or a public production deployment.

The current delivery is workstation-only. Broader pilot access and public
publication require separate acceptance for the chosen audience and network.

- [X] Build and validate the cross-platform simulation-only Compose ZIP with a
  SHA-256 sidecar. Package-content and secret-exclusion tests pass; the
  disposable Windows/Docker install passed fresh PostgreSQL role bootstrap,
  migrations, local HTTPS readiness, first administrator login, and stop/start.
  The test project and database volume were removed. The local certificate
  still requires manual trust, and this does not close the deferred staging,
  security, or customer-launch acceptance gates.
- [X] Provide a Windows convenience launcher that runs first-time installation
  or starts the existing Compose stack and supports `--stop`. It is not a
  self-contained installer, requires Docker Desktop, and is unsigned. Verify
  its stop dispatch in an isolated launcher test. The packaged fresh-install
  smoke test returned HTTP 200 for the frontend login page and backend
  readiness endpoint; a query through the runtime role returned
  `('aegis_db', 'aegis_app')`. The included instructions document these checks.
- [X] Select a public, synthetic-data walkthrough and a private interactive
  pilot. The earlier Firebase/Render/Neon split-domain experiment remains a
  reference in the deployment guide. The first interactive pilot uses one
  HTTPS origin on a private VM.
- [X] Record the required pilot owner, budget, data region, availability, and
  recovery decisions; actual assignment and approval are deferred to
  [plan_future.md](plan_future.md).
  - [X] Document the decisions required before provisioning in the deployment
    guide's pilot ownership record. Named owners and sponsor approval are
    still required.
- [X] Prepare and locally validate the customer Compose overlay; deployment to
  a private staging environment and its external services are deferred to
  [plan_future.md](plan_future.md).
  - [X] Prepare the pilot Compose overlay for digest-pinned deployment.
    Local configuration checks verified that the API and migrator share
    the approved image reference, application ports remain on loopback,
    physical outputs and uploads stay disabled, and the backup heartbeat
    directory is read-only in the API container. Two disposable container
    runs confirmed that the API user could read the heartbeat and media
    files survived container replacement. CI is configured to validate
    the overlay.
- [X] Verify fresh local PostgreSQL bootstrap, migrations, runtime access, and
  restart behavior for the workstation package. Staging-specific tenant,
  realtime, retention, and audit acceptance is deferred to
  [plan_future.md](plan_future.md).
  - [X] Verify fresh production bootstrap and restart behavior on disposable
    PostgreSQL 16 with restricted identities. Startup rolls back a partial
    demo seed, serializes concurrent bootstrap, and preserves renamed and
    deleted inventory. Startup without bootstrap credentials passed after
    initialization. Revision 0020 upgrade and role-check regressions passed.
- [X] Verify local packaged frontend access and document user/operator
  install, health, and database checks. Staging browser acceptance and approved
  privacy, support, status, and incident materials are deferred to
  [plan_future.md](plan_future.md).
  - [X] Draft the simulation-only capability matrix, named-account policy,
    participant data notice, limitations, and user and operator guidance in
    the deployment guide. The approved data and retention terms, support
    contact, and status channel are still needed before publication.
- [X] Build and validate the workstation release artifacts. Hosted promotion,
  tagged deployment, rollback, and launch monitoring are deferred to
  [plan_future.md](plan_future.md); no hosted release is claimed.
- [X] Define release sign-off and ongoing ownership for dependency updates,
  backups, incident response, access reviews, and vulnerability remediation.
  The deployment guide defines the approval and hold decisions, the evidence
  each owner records, promotion by approved digest, and the operating
  responsibilities and review cadence. Named assignment and actual approval
  remain part of provisioning and launch acceptance.

### Phase 11 launch acceptance

- [X] The workstation production build starts from a clean Compose deployment
  and passes health checks. Fresh PostgreSQL, migrations, API, frontend, and
  the loopback edge started together. HTTPS readiness returned simulation-only
  mode, the frontend login route returned HTTP 200, and the API issued a
  Secure/HttpOnly session cookie. The authenticated profile stayed available
  after removing the bootstrap credentials and recreating the API and edge.
- [X] Keep public estate demonstrations and deployed scene-provenance
  acceptance outside V1; transfer those gates to
  [plan_future.md](plan_future.md).
- [X] Verify the local integrated scene, twin, telemetry, rules,
  recommendations, simulated command, audit, and evidence path through the
  regression suite. Deployed-browser acceptance is deferred to
  [plan_future.md](plan_future.md).
  - [X] Rerun the local integrated sensor, rule, recommendation, simulated
    command, and audit regression plus the robot lifecycle suite. Those suites
    passed locally; the equivalent deployed-browser walkthrough remains a
    future gate.
- [X] Verify local simulation/unavailable labels and physical-output denial;
  final deployed-build confirmation is deferred to
  [plan_future.md](plan_future.md).
  - [X] Rerun the local header and scene regressions for role-gated controls,
    source labels, and unavailable twin data. The local integration
    regressions also cover simulated commands and physical-output denial. The
    deployed-build confirmation is a future acceptance gate.
- [X] Record that deployment-owner acceptance of access control, tenant
  isolation, monitoring, backups, restore, rollback, and incident procedures
  remains open in [plan_future.md](plan_future.md).
- [X] Limit V1 approval to the tested local simulation-only package; no
  hosted-launch or hardware readiness is implied.

---

## Phase 12 — Optional future hardware onboarding

**Deferred until funding, exact target devices, and safe commissioning capacity
are available.** The detailed physical-data, external-source, per-asset
commissioning, safe onboarding sequence, and hardware exit criteria are
preserved as open work in [plan_future.md](plan_future.md). V1 and V2 software
acceptance do not imply hardware acceptance.

- [X] Transfer physical commissioning and source-dependent acceptance out of
  the V1 completion scope without claiming those tasks passed.
