# Aegis Deferred Work and Future Acceptance

**Status:** Open/deferred; no item below is claimed complete. These items are
not blockers for the verified local, simulation-only V1 workstation package,
but remain prerequisites for broader customer deployment or physical
commissioning. Reopen an item only when its required owner, environment,
evidence, or equipment is available.

The current V1 boundaries and package evidence are recorded in
[plan.md](plan.md). Customer-driven software improvements are planned in
[plan_v2.md](plan_v2.md).

## External V1 launch and acceptance gates

### Site imagery and scene acceptance

- [ ] Obtain a named pilot site and verify coverage, resolution, data
  provenance, and commercial/product-use rights for any imagery/elevation
  provider. The owner's current preference is free/open data; no global,
  indefinitely free high-detail provider has been verified.
- [ ] Implement a georeferenced satellite/terrain view only after the provider
  and coverage are approved. Clearly label source, resolution, inferred
  geometry, and surveyed geometry.
- [ ] Complete scene acceptance with an actual screen reader and touch device.
  Existing local keyboard, responsive, and accessibility-tree evidence does
  not substitute for those sessions.
- [ ] Before any public 3D demonstration, verify that visible geometry,
  coordinates, telemetry, and hardware status match their documented source
  and provenance.

### Owner, hosting, and customer operations

- [ ] Assign accountable environment and service owners; agree on budget, data
  region, availability, recovery objectives, support contact, status channel,
  and approval before provisioning.
- [ ] Deploy an isolated staging environment with production-like PostgreSQL,
  HTTPS, external secret management, persistent backup/media storage,
  restricted network access, and simulation-only adapters.
- [ ] Complete authenticated browser acceptance on that staging build,
  including tenant separation, real-time updates, retention, audit history,
  restart, dependency outage, restore, and rollback.
- [ ] Publish approved privacy/data-retention terms, capability matrix,
  account/demo policy, limitations, support and incident procedures before
  inviting real customer data or users.
- [ ] Promote only a tagged, reviewed artifact with a documented rollback;
  monitor errors, latency, resource use, and security alerts during the
  approved launch period.
- [ ] Obtain written launch approval limited to the tested deployment scope;
  do not imply hardware readiness from simulation tests.

### Deployment security and edge

- [ ] Verify approved secret-manager injection, image/layer contents, bootstrap
  credential removal, and release-image boundaries in the chosen environment.
- [ ] Verify TLS trust, allowed hosts, session/cookie behavior, service
  identities, and external signing/mTLS identity provisioning where enabled.
- [ ] Verify per-client and aggregate provider-edge limits using the actual
  trusted-proxy chain and client attribution on staging.
- [ ] Complete an independent deployment/release security and tenant-isolation
  review for the chosen environment; resolve critical/high findings and record
  accepted residual risks. The earlier Phase 10 code review and remediation
  are documented in `plan.md` but do not substitute for environment-specific
  release acceptance.
- [ ] Observe a clean-checkout CI run with clean container builds and migrations
  for the exact tagged candidate; local test results are not remote CI evidence.

### Monitoring, backup, and performance

- [ ] Connect shared monitoring for the app, database, queue, storage, and
  backup heartbeat; verify alert delivery, recovery, and accountable response.
- [ ] Schedule encrypted backups to access-controlled durable/off-device
  storage; verify retention, restore, tamper detection, recovery-point and
  recovery-time objectives, and failure alerts.
- [ ] Enable media uploads only after durable storage, access controls,
  retention, and restore behavior are tested.
- [ ] Run a representative load/soak on chosen pilot infrastructure covering
  API, browser, telemetry, WebSocket clients, resource use, and recovery.
  Compare measurements with agreed release targets and resolve measured
  bottlenecks.

### V1 capability acceptance in a deployed environment

- [ ] Review the packaged simulation-only capability labels and physical
  output denial on the approved deployed build.
- [ ] Trace one workflow through scene/twin, telemetry, rules,
  recommendation, simulated command, audit, and evidence in the deployed
  browser; compare to the local regression evidence.
- [ ] Assign owners and exercise access control, tenant isolation, monitoring,
  backups, restore, rollback, incident handling, and release sign-off.

## Optional live service and data integration

- [ ] If Vryndara-connected operation is in the release scope, deploy the
  actual service and complete an authenticated, tenant-scoped end-to-end
  round trip with observed health, timeout, error, and recovery behavior.
- [ ] Verify production certificate-to-tenant authorization for any remote
  gRPC identity; mTLS transport identity alone is not tenant authorization.
- [ ] Integrate actual route/task and sensor-coverage data sources only after
  selecting, licensing, and validating those sources; otherwise keep those
  layers visibly unavailable.
- [ ] Provide paired simulation and physical snapshots for the same asset only
  after real telemetry is available; never fabricate the physical side.

## Phase 12 — Optional physical hardware onboarding

Do not begin until funding, exact supported equipment, a named commissioning
owner, and safe bench/field capacity are available. Hardware is not required
for V1 or the software-focused V2 workflows.

### Per-asset onboarding record

- [ ] Record manufacturer/model, unique physical ID, site/zone, interface,
  protocol, wiring/power needs, documented operating limits, supported
  telemetry/commands, safe state, firmware/adapter version, and evidence owner.
- [ ] Verify the driver, protobuf, adapter, and gateway; identify hardware by
  stable identity rather than an assumed USB port.
- [ ] Bench-test power and wiring safely; validate sensor units/range or
  actuator command/acknowledgment and unsupported-command rejection.
- [ ] Register a distinct physical device in the tenant-scoped twin, associate
  it with surveyed location where known, and preserve simulator records as
  simulated.
- [ ] Verify telemetry freshness/history/alerts or command authorization,
  interlocks, acknowledgment, audit, offline behavior, reconnect, and safe
  output behavior for that asset.
- [ ] Record dated observed results and distinguish owner-reported from
  independently witnessed evidence. Keep unresolved limitations and fail-safe
  gaps visible.

### Safe onboarding sequence

1. **Sensors:** start with one supported sensor; document calibration/units
   and validate real telemetry before using it for rules or AI.
2. **Low-voltage actuators:** proceed only after bench tests, correctly rated
   driver hardware, isolation/protection, and hardware-specific interlocks.
   Never connect mains loads, pumps, motors, or relays directly to GPIO.
3. **Water and waste equipment:** onboard level/flow sensors before pumps,
   valves, compactors, or conveyors; validate mechanical limits, fail-safe
   state, local emergency stop, and equipment-owner commissioning.
4. **Robots:** document the exact controller/ROS 2 distribution, coordinate
   frame, topics/actions, obstacle and speed limits, emergency stop, and
   recovery procedure before enabling motion.
5. **Security, camera, and access equipment:** complete privacy, retention,
   access-control, physical safety, audit, and local fail-safe reviews before
   installation or control.
6. **Gateways and multiple locations:** identify a local gateway per site;
   specify managed identities, encrypted gateway-to-backend communication,
   network segmentation, update strategy, monitoring, and outage behavior.
   Never expose the loopback-only V1 workstation edge to a LAN/WAN.

### Hardware exit criteria

- [ ] Every commissioned asset has its own completed record and tested
  telemetry/command/safety path appropriate to its capabilities.
- [ ] Unavailable sensors, robots, camera feeds, and physical outputs remain
  explicitly unavailable rather than represented by simulated values.
