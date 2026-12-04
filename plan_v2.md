# Aegis V2 — Customer-Validated Product and Software Plan

**Status:** Proposed; discovery and implementation have not started.  
**V1 baseline:** A local, simulation-only workstation package with a working
Next.js frontend, FastAPI backend, and PostgreSQL database. The user verified
the packaged frontend, backend readiness, runtime database connection, and
local HTTPS on 2026-12-04. This is not a live-field or production-hosted pilot.

V2 should make the product more useful through verified customer workflows,
not by adding features without evidence. The first target remains commercial
growers, greenhouse/nursery operators, and agricultural estate teams, as
described in [problem.md](problem.md).

## Product goal

Help an operator distinguish a real crop-zone irrigation need from stale or
bad telemetry or an equipment-delivery problem; decide what to do next; record
the inspection or irrigation outcome; and give a supervisor clear evidence of
what happened and why.

## Customer hypotheses to validate

These are hypotheses, not confirmed customer findings:

- Sensor dashboards, controller schedules, and maintenance notes are separate,
  making it hard to tell whether a dry reading is current, irrigation was
  attempted, or a pump/valve failed.
- Operators need a fast, reliable way to review zone state, alert evidence,
  recommendation rationale, and recent actions in one workflow.
- Supervisors need to reconstruct who reviewed, approved, or performed an
  action and whether conditions improved.
- Site setup and keeping zone, crop-stage, equipment, and sensor records
  accurate may be a barrier to adoption.

## Product guardrails

- Keep V2 simulation clearly labeled until a real source is connected and
  validated; never present generated or stale readings as measured telemetry.
- Treat recommendations as advisory. A human must approve consequential
  actions; physical control remains disabled until separately commissioned.
- Keep tenant authorization, auditability, data provenance, and safe failure
  behavior as requirements for every workflow.
- Prefer existing frontend, API, database, and adapter patterns; avoid a broad
  rewrite or a new platform until customer evidence justifies it.
- Do not prioritize blockchain, autonomous control, or additional AI models
  unless discovery shows they address a verified customer need.

## Phase 0 — Discover and select the first workflow

- [ ] Interview growers/operators and supervisors from the target customer
  segment; record role, site context, current tools, and observed workflow.
- [ ] Validate the alert-to-decision-to-inspection problem using a realistic
  example. Separate confirmed pain from assumptions and collect counterexamples.
- [ ] Observe a user completing the current V1 walkthrough; record confusion,
  extra steps, missing information, and where the UI suggests data is live when
  it is only simulated.
- [ ] Baseline time to identify a zone issue, decide the next action, record an
  outcome, and explain the event to a supervisor.
- [ ] Select one narrow V2 pilot workflow and define success measures with
  participating users before committing to feature scope.

**Exit:** A written problem statement, evidence log, primary user and
supervisor roles, current-state workflow, prioritized pain point, and agreed
success measures. If the evidence does not support the irrigation workflow,
revise the target before implementation.

## Phase 1 — Make the interface task-oriented and transparent

- [ ] Organize the main dashboard around actionable crop-zone status, recent
  alerts, unresolved work, and data freshness rather than a collection of
  disconnected feature pages.
- [ ] Let users drill from a dashboard summary into a zone, sensor/asset,
  evidence, and related history without losing context.
- [ ] Make scene selection, search, filters, visible layers, and asset details
  affect the same persisted site and operational records.
- [ ] Add consistent loading, empty, stale, unavailable, validation, success,
  and permission-denied states with a clear next step.
- [ ] Add an onboarding path that explains simulation mode, creates or selects
  a site, and shows where example data ends and customer data begins.
- [ ] Validate navigation and primary tasks with keyboard use, assistive
  technology, responsive layouts, and actual touch devices before claiming
  those acceptance outcomes.

**Exit:** A first-time operator can orient to the selected site, identify a
zone requiring attention, find the supporting data and freshness, and reach
the next task without relying on undocumented shortcuts.

## Phase 2 — Complete the site, zone, crop, and equipment workflow

- [ ] Provide reliable create, view, edit, archive, and restore flows for
  customer sites and their tenant-scoped zones.
- [ ] Let an authorized user configure crop type/stage and operating targets
  per zone, with units, valid ranges, effective dates, and a visible change
  history.
- [ ] Maintain equipment and probe inventory with stable identity, location,
  status, source, calibration/freshness metadata, and service history.
- [ ] Support validated import/export for initial inventory where discovery
  confirms it reduces setup effort; report row-level validation errors rather
  than silently skipping records.
- [ ] Persist UI changes through authenticated backend APIs and database
  migrations; preserve data across reloads, sign-in changes, and service
  restarts.

**Exit:** A tenant-authorized operator can create and maintain a usable site
model end to end; invalid or unauthorized writes are rejected and audited.

## Phase 3 — Deliver the alert-to-decision-to-outcome loop

- [ ] Present a zone alert with source, timestamp, units, freshness, recent
  readings, configured crop-stage target, and relevant irrigation/equipment
  history.
- [ ] Offer an explainable next-step record such as inspect, irrigate, defer,
  or stop; include reasons, uncertainty/limitations, and data needed to
  improve the decision.
- [ ] Allow authorized users to acknowledge, assign, comment on, defer, and
  resolve alerts with an audit trail and clear ownership/status.
- [ ] Record the operator's irrigation or inspection outcome, including
  equipment result and follow-up action; link that result to the original
  alert and supporting evidence.
- [ ] Show whether conditions recovered using a subsequent valid reading;
  never infer recovery from a command acknowledgement alone.
- [ ] Make the workflow usable with simulated data now while preserving
  separate status labels for simulated, configured, unavailable, stale, and
  physically verified inputs.

**Exit:** A user can reproduce the full workflow from evidence to decision to
outcome, and a supervisor can explain the timeline from persisted records.

## Phase 4 — Improve telemetry quality and integration readiness

- [ ] Define and document a versioned telemetry contract for device identity,
  tenant/site/zone association, timestamp, units, quality, and source.
- [ ] Reject or quarantine malformed, out-of-range, duplicate, stale, or
  mis-scoped readings with an actionable diagnostic and audit event.
- [ ] Show connection health and last successful reading per configured
  source; distinguish no data from a measured zero or a healthy empty queue.
- [ ] Add replayable synthetic fixtures for normal, delayed, invalid, duplicate,
  and recovery scenarios to exercise the UI and backend consistently.
- [ ] Add live provider/device adapters only when a specific customer source,
  owner, test data, and safe acceptance environment are available; keep actual
  hardware commissioning in [plan_future.md](plan_future.md).

**Exit:** Users can judge data quality and provenance before acting, and tests
cover ingestion, isolation, freshness, errors, and recovery.

## Phase 5 — Add useful decision support only when evidence permits

- [ ] Establish a transparent rules-based baseline for irrigation/inspection
  decisions using configured crop-stage targets and valid recent readings.
- [ ] Compare any forecast to a documented simple baseline; report forecast
  window, uncertainty, missing inputs, and error metrics.
- [ ] Validate recommendations against observations across relevant sites,
  crop stages, and conditions before presenting them as field decision
  support.
- [ ] Keep recommendations advisory and human-reviewed; measure false alarms,
  missed events, and whether the recommendation changes the operator's action.
- [ ] Add model monitoring, versioning, reproducibility, and a safe fallback
  before using any learned model in a customer workflow.

**Exit:** A customer can inspect why a recommendation appeared and what
evidence supports it; no claimed field benefit lacks field evidence.

## Phase 6 — Supervisor, audit, and operational value

- [ ] Provide a supervisor view of unresolved alerts, assigned work, overdue
  inspections, and recent outcomes with tenant-scoped permissions.
- [ ] Export a readable evidence report linking readings, provenance,
  recommendations, user decisions, command/inspection outcomes, and audit
  events.
- [ ] Make role-specific access and sensitive-data handling clear in the UI;
  test cross-tenant access denial and every state-changing permission.
- [ ] Agree with pilot users on retention, export, backup, and deletion
  expectations before handling real operational data.

**Exit:** A supervisor can review the evidence and team follow-through without
reconstructing events from disconnected tools.

## Phase 7 — V2 pilot and release acceptance

- [ ] Run the selected workflow with a customer-approved, simulation-only pilot
  dataset before using live operational data.
- [ ] Measure the Phase 0 success metrics and usability findings; fix the
  highest-impact blockers and record remaining limitations.
- [ ] Test the complete browser/API/database path, tenant isolation, migrations,
  backup/restore, restart, dependency failure, and upgrade/rollback.
- [ ] Define deployment owner, support path, privacy notice, data region,
  availability and recovery objectives, and incident process before any
  hosted or wider customer rollout.
- [ ] Update user/operator docs and capability labels to match the tested
  release exactly.

**Exit:** Pilot users can complete the target workflow with traceable data,
reliable recovery, and measured value. Wider launch still requires the
deployment and external acceptance gates in [plan_future.md](plan_future.md).

## Cross-cutting definition of done

- The UI reads and writes the authoritative tenant-scoped API/database state;
  a refresh or restart does not lose a successful operation.
- Every state-changing action has authorization, validation, an explicit
  result, and appropriate audit evidence.
- Data source, freshness, quality, and simulation/live status are visible.
- Frontend tests, backend/API tests, migration/database integration tests, and
  focused end-to-end workflow tests cover the changed behavior.
- Keyboard, screen-reader, responsive, and touch claims are based on observed
  acceptance, not only component tests.
- No benchmark, prediction, water-saving, uptime, or safety claim is published
  without evidence for the stated context.
