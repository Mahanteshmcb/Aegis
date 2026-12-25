# Aegis V2 Simulation Pilot Acceptance Template

**Status:** Template. No customer participation or field benefit is inferred.

## Pilot scope

- Workflow: zone alert -> evidence -> next-step decision -> outcome -> supervisor review
- Dataset: simulation-only, replayable, tenant-scoped
- Physical control: disabled
- Field claim: none

## Participant evidence

Record the following separately from software test evidence:

- participant role
- date and UTC time
- task start and completion timestamps
- observed confusion or extra steps
- missing evidence or data
- whether the user understood simulation versus measured status
- supervisor reconstruction result

## Required success measures

Measure from an actual observed walkthrough:

- time to identify the affected zone
- time to distinguish freshness and source
- time to record a decision and outcome
- time for a supervisor to explain the timeline
- task completion rate
- permission-denial and recovery behavior
- unresolved usability findings

## Gate record

| Gate | Evidence | Result |
| --- | --- | --- |
| Customer approves simulation-only scope | Participant approval record | Pending |
| Operator completes target workflow | Observed walkthrough | Pending |
| Supervisor reconstructs timeline | Observed walkthrough | Pending |
| Highest-impact blockers resolved | Regression evidence | Pending |
| Browser/API/database path tested | Automated test record | Pending |
| Tenant isolation tested | Automated test record | Pending |
| Backup/restore tested | Deployment record | Pending |
| Remaining limitations documented | Review record | Pending |

Only after customer-approved evidence can the pilot workflow be described as
participating-user validated.
