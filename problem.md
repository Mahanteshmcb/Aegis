# The problem Aegis exists to solve

## Customer and problem

Aegis is for commercial growers, greenhouse and nursery operators, and
agricultural estate teams. Their crews need to decide which crop zone needs
water, which reading deserves a follow-up, and which pump or valve needs
attention. Sensor dashboards, controller schedules, and maintenance notes can
leave those decisions disconnected. An operator may see dry soil without
knowing whether the reading is current, irrigation was already attempted, or
the equipment failed to deliver water. A supervisor needs to see what happened,
who approved the response, and whether conditions recovered.

## What Aegis solves today

Aegis gives a team one place to model crop zones and equipment, see simulated
readings and alerts, rehearse an interlocked irrigation response, and review
the decision and its outcome. The existing soil and maintenance heuristics
give operators a starting point for inspection. The current evidence comes
from software simulation. Growers can use it to rehearse their workflow and
identify gaps before connecting equipment. Field accuracy, water savings, and
equipment uptime still need customer evidence.

## Problems to solve next

- **Irrigation decisions.** Give the grower enough context to decide whether
  to inspect, irrigate, defer, or stop. Use zone-specific crop stages and
  moisture limits, probe freshness, recent irrigation, and flow evidence to
  help distinguish dry soil from bad telemetry or a delivery failure.
- **Prediction that changes a decision.** Estimate which zone is likely to
  leave its target range before the next inspection. Show the forecast window,
  supporting observations, and uncertainty. Compare against simple baselines
  using field observations from different crop cycles and conditions.
- **Equipment maintenance.** Help crews notice a pump, valve, or probe that may
  need attention. Use operating hours, pressure or flow where available,
  repeated faults, and service history. Let the crew record the inspection and
  whether it resolved the issue.

## Future customer requirements

- Growers can configure targets by zone and crop stage, review measured versus
  simulated data, and recognize missing, stale, and uncalibrated readings.
- Operators can review recommendations before acting. Commissioned control
  respects approved schedules, operating limits, interlocks, and manual stop.
  The system records the command outcome and handles loss of connectivity.
- Supervisors can trace observations, operator decisions, equipment responses,
  and maintenance outcomes in one record with access appropriate to each role.
- A pilot should track time to identify a problem, time to resolve it, forecast
  errors and false alarms, and irrigation volume where measured. Prioritize work
  that improves those decisions or makes the workflow safer and easier to audit.
