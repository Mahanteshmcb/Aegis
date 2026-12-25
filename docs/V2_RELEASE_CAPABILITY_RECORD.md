# Aegis V2 Release Capability Record

**Status:** Software evidence recorded. External customer, hardware, hosted,
and physical-device acceptance remains open.

## Verified software capabilities

| Capability | Verified status | Evidence |
| --- | --- | --- |
| Tenant-scoped zones and inventory | Implemented and regression-tested | Zone, role, alert, and digital-twin suites |
| Alert evidence and outcomes | Implemented and regression-tested | Alert workflow and evidence-report API tests |
| Device/source/freshness labels | Implemented | Digital-twin snapshot and devices UI |
| Telemetry quarantine | Implemented and regression-tested | Malformed, stale, duplicate, and out-of-range tests |
| Replayable synthetic fixtures | Implemented | Normal, delayed, invalid, duplicate, and recovery fixture API |
| Rules-based irrigation baseline | Implemented and regression-tested | Tenant crop targets and fresh/stale/missing readings |
| Recommendation response metrics | Implemented and regression-tested | Tenant accept/reject/defer counts; false alarms and missed events remain unavailable |
| Supervisor work summary | Implemented | Unresolved, overdue, assigned, and recent outcomes |
| Evidence export | Implemented | Tenant-scoped JSON report with audit references |
| Role and tenant isolation | Implemented and regression-tested | Viewer denial, custom roles, cross-tenant device tests |
| SQLite migrations and startup | Implemented and regression-tested | Clean, partial, and metadata-created database cases |

## Not claimed

- Live provider or physical-device integration
- Physical control or irrigation execution
- Survey-grade estate geometry
- Customer-validated field benefit
- Water-saving or safety benchmarks
- Production availability or recovery objectives
- Customer-approved retention or deletion terms
- Actual tablet, touch, or assistive-technology acceptance

## Automated evidence

The following passing software runs were observed:

- 65 backend/API/database tests
- 77 frontend Jest tests across 8 suites
- 26 database/PostgreSQL initialization tests (5 environment-dependent skips)
- Next.js production build

These runs do not replace customer walkthroughs or live-device commissioning.
