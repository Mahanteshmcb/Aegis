# Phase 8 AI capability and learning governance

## Operating boundary

The digital-twin recommendation endpoint uses the deterministic
`aegis_digital_twin_state_heuristics` engine, version `1`. It reads current
tenant-owned device state, returns stable evidence references and an
uncalibrated confidence status, and does not issue device commands. Its
recommendation identifiers change when their evidence changes.

Operator accept/reject/defer responses are not model updates. Responses are
tenant- and actor-scoped, audited, correctable, and deletable. The evaluation
consent defaults to off. Without consent, the record stores the response and
evidence references only; with consent, it may also store a bounded
recommendation/evidence snapshot for up to 180 days. A correction supersedes
the prior label for evaluation and withdraws its saved snapshot. The scheduled
retention task deletes expired records.

No chat or telemetry path trains a model or performs online adaptation. The
consented feedback is capture infrastructure only; no training pipeline
consumes it. A separate simulation-only evaluator exercises a seeded synthetic
dataset, leave-one-condition-out validation, a mean-label baseline, fixed
acceptance thresholds, and reproducible reports. Synthetic labels are not
representative field observations and are never treated as consented operator
data.

The simulation model registry stores source fingerprints and evaluation
reports, requires a passing report and reviewer identity for promotion, keeps
a rollback version, and defaults to disabled. Its emergency-disable switch and
model versions apply only to simulation; the registry does not load or execute
model artifacts. No field model is promoted or enabled for physical control.
Simulated drift checks exercise the monitoring threshold logic but do not
establish field drift.

Legacy scheduled jobs that target registered automation devices are now
permission- and tenant-scoped at creation and rechecked at execution for
online status, fresh heartbeat, interlock, tenant emergency/rule safety, and
the shared command allowlist. Jobs persist an explicit operator-confirmation
decision; command/device/parameter edits require renewed confirmation, and
immediate runs recheck permission, current device safety, and confirmation.
Blocked scheduled commands are audited with the scheduler identity and rule
evidence when available. Device-less public jobs are rejected. HVAC schedule
creation and updates require `devices.control`, a tenant-owned zone with
exactly one registered automation device, configured setpoint bounds, a fresh
online device, and persisted operator confirmation when required. Changing a
schedule's target requires renewed confirmation. The scheduler rechecks the
same conditions before creating a device-targeted job; a blocked schedule is
disabled and audited. No device-less setpoint command remains enabled. The
digital-twin manual, automated, legacy scheduled-device, and scheduled robot
paths reserve a persisted one-second per-device command interval atomically;
`stop`/`off` bypass this interval. Automated twin policies also use the shared
allowlist, bounds, freshness, interlock, tenant safety, and commissioning
checks. An uncommissioned automated action is fail-safe blocked; a policy flag
cannot bypass commissioning. Automation-device heartbeats must remain
current; stale or missing heartbeats intentionally block execution.

The local-IoT command endpoints now use the same command allowlist, tenant
emergency-stop, freshness, interlock, operating-bound, and confirmation checks.
They operate only on the in-memory local simulator, enforce a per-device
one-second command interval, and label results as simulation. The legacy
superadmin scene-admin broadcast endpoint is disabled and records a blocked
audit decision rather than emitting an unscoped event.

Direct robot-task and navigation requests now require a tenant-owned digital
twin, an allowed operation, fresh online state, manual control mode, bounded
numeric task data, and explicit confirmation for non-simulation,
uncommissioned, or policy-gated devices. Robot-task responses must match the
requested task ID and report `SUCCESS`; scheduled gRPC assignment is limited
to registered simulation robots and checks persisted task confirmation,
control mode, freshness, and safety before dispatch. A service-level success
is not independent proof of physical execution or device acknowledgment.

Non-empty command parameters must match per-device configuration: digital-twin
devices use `automation_policy.operating_bounds`, and legacy automation devices
use `capabilities.operating_bounds`. Each parameter must have finite numeric
`min`/`max` bounds or an explicit `allowed_values` list; unknown, malformed, or
out-of-range values are rejected before dispatch.

Uncommissioned command-capable devices and devices explicitly configured with
`automation_policy.require_operator_confirmation=true` require confirmation
at manual dispatch; the scene and actuator pages prompt before sending.
`stop`/`off` remain available without confirmation. Scheduled jobs persist
explicit approval, and command edits require renewed approval. HVAC schedule
approval is persisted and must be renewed after target changes. Automated
actions on uncommissioned devices fail safe and are audited rather than
dispatching. The commissioning state is not self-service and awaits the
Phase 10 commissioning workflow.

Blocked and accepted command decisions across digital-twin manual and
automated control, Local-IoT simulation, equipment, lab automation, HVAC and
legacy schedules, and robot-task dispatch include command IDs, categorized
decisions, block reasons where applicable, confirmation state, actor/system
identity, and dispatch/acknowledgment status. Safety blocks include the
applicable rule version and input reference when available. Simulation success
is explicitly labeled as simulated and does not claim physical acknowledgment.
The direct Vryndara actuation endpoint remains disabled and audited.

## Capability registry

| Capability | Verified input and output | Service, endpoint, model | Operational status and evidence |
| --- | --- | --- | --- |
| Digital-twin maintenance, optimization, and adaptation guidance | Tenant-owned `DigitalTwinDevice.state`; JSON recommendations include `recommendation_id`, effect text, evidence references, sample time, warnings, and `confidence_status`. | `GET /api/v1/digital-twin/health`; `aegis_digital_twin_state_heuristics` v1. | Local and covered by `tests/test_phase8_safety_rules.py`. It is a current-state heuristic, not a trained or historical model. |
| Vryndara kernel transport | `Kernel.Publish` sends a `Signal` with tenant, request/correlation/trace IDs and a text prompt; `Kernel.Subscribe` returns a correlated `TASK_RESULT`. `Register` and `SUBSCRIBED` establish readiness. Result content is parsed as a JSON object when possible; the transport does not define a per-agent output schema. | `vryndara.Kernel` in `ai/protos/vryndara.proto`; `VryndaraConnector` in `ai/vryndara_connector.py`; host/port configured by `VRYNDARA_HOST`/`VRYNDARA_PORT`. No model version is provided by this contract. | A live local round trip was verified on `127.0.0.1:50061`; `50051` remains owned by the pre-existing service. Focused tests cover single delivery, unique signal IDs, response correlation, and long Brain deadlines. |
| Compliance research | Framework plus optional query; connector adds tenant and project context. The API validates findings/controls and a summary. | `POST /api/v1/research/research/framework`; `research_compliance_framework`; `researcher-1` via `Kernel.Publish`/`Subscribe`. | A live tenant-scoped request/response succeeded. The local search test returned no authoritative result for the test control query; the agent correctly declined to assert its title. Research output still needs source verification. |
| Requirement research | Framework and requirement ID; connector sends a tenant-scoped research task. The result is a generic JSON object, not a versioned requirement schema. | `research_specific_requirement`; `researcher-1`; no dedicated HTTP route was found. | Connector capability only; no live endpoint/model verification. |
| Audit-log analysis | Up to 50 tenant-filtered audit entries containing event type, sensor ID, timestamp, and data hash. API returns validated findings and a summary. | `POST /api/v1/research/analysis/logs`; `analyze_audit_logs`; `brain-1`. | A live Brain analysis succeeded on synthetic failed/successful login events. No production audit records were sent. |
| Compliance-gap analysis | Framework and a map of control IDs to implementation booleans. Connector returns a generic JSON object; no strict response schema is enforced at the connector boundary. | `assess_compliance_gap`; `brain-1`; no dedicated HTTP route was found. | Connector capability only; remote model/version and live availability are not verified. |
| Audit-script generation | Framework, check type, optional zone. API requires non-empty script text and returns it without executing it. | `POST /api/v1/research/generate/audit-script`; `generate_audit_script`; `coder-1`. | A live Coder response was returned and inspected, not executed. It failed the requested output semantics, so generated code is not production-ready. |
| Media screenplay generation | Tenant-scoped text; JSON response includes screenplay and explicit video-render status. | `POST /api/v1/research/generate/screenplay`; `generate_screenplay`; `media-director`. | A live synthetic Aegis-to-Media round trip succeeded with tenant/correlation metadata. The agent reports rendering unavailable and creates or uploads no video file. |
| Remediation-code generation | Issue description and compliance framework; generic JSON result. | `generate_remediation_code`; `coder-1`; no dedicated HTTP route was found. | Connector capability only; no generated code is run automatically; live model is unverified. |
| Vryndara robotic command | The connector method always raises `VryndaraRequestError`; it cannot return a successful actuation result. | `POST /api/v1/research/robotic/command`; `send_robotic_command`. | Deliberately unavailable and audited as blocked. Device actuation must use the authorized Aegis adapter/control path. |
| Local energy scheduling | Consumption/generation sequences, battery capacity, state of charge, and optional forecast; returns balance or a simulated schedule. | `ai/energy_management.py`; no Vryndara RPC or deployed model. | Local helpers tested in `tests/test_day58_adaptive_energy.py`; not a device command. |
| Local maintenance scoring | Normalized readings or unit-to-score mappings; returns a bounded heuristic score, priority, and schedule. | `ai/predictive_maintenance.py`; no Vryndara RPC or model registry. | Unit tests in `tests/test_predictive_maintenance.py`; not a calibrated model. |
| Soil-health prediction | Eight mycelial features map to three N/P/K outputs; an optional PyTorch model may load from a caller-supplied path, otherwise a heuristic path is used. Synthetic data generation and training helpers exist. | `SoilHealthPredictionEngine` in `ai/soil_health_prediction.py`; sensor fields are defined in the sensor protobuf. | Unit tests exist in `tests/test_soil_standalone.py` and `tests/test_ml_model_validation.py`. No field-calibrated dataset, promoted model version, or deployed prediction endpoint is verified. |
| Succession orchestration | Zone context, crops, sensor/weather inputs, and local trigger rules; produces robotic actions through the separate robotics connector. | `SuccessionOrchestrationEngine` in `ai/orchestrator.py`; robotics contract includes `RoboticFleetService.SendTask`, `NavigateTo`, and `EmergencyStop`. | Prototype/local behavior only. The Vryndara robotic command method is disabled; no AI-originated command path is enabled. Physical commissioning remains open. |

## Learning and promotion policy

1. **Feedback capture** is an operator label, not a model update. Only records
   with explicit evaluation consent and an unexpired retained snapshot may be
   considered for future offline evaluation.
2. **Calibration** requires a documented, representative labeled dataset and
   reproducible held-out evaluation. A confidence number is not calibrated
   merely because a heuristic returns one.
3. **Training/model promotion** has a simulation-only harness and metadata
   registry. The soil heuristic's run uses seed `20261112`, 600 generated
   samples, and leave-one-condition-out validation; measured MAE is `0.1174`
   versus a mean-label baseline MAE of `0.2800` (RMSE `0.1558`), passing the
   synthetic threshold of MAE `<= 0.20` and beating baseline. These figures
   validate the harness only; they are not field model metrics. Production
   training, packaging, and promotion remain disabled pending field evidence.
4. **Online learning and autonomous high-impact actions are prohibited.**
   Recommendation feedback cannot dispatch a command, and no Vryndara service
   response may bypass Aegis permission, safety, adapter, acknowledgement, and
   audit checks.
5. **Unavailable inputs fail closed.** Missing/stale evidence, an unavailable
   Vryndara service, invalid response schema, a denied permission, an active
   emergency stop, or an interlock must not be converted into a successful
   recommendation action.

The local Vryndara protocol tests do not certify a deployed kernel, agent,
model, or live round trip. Those require a matching remote service and remain
deployment/verification work.

The synthetic simulation acceptance is not a substitute for field
calibration. A representative, consented evaluation dataset and a separately
packaged candidate model artifact are still required before field baselines,
production promotion, or physical use. No synthetic metrics are reported as
field performance.
