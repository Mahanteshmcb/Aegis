# Aegis V2 Data Governance Proposal

**Status:** Proposed for pilot review; not approved by a customer.

This document is a boundary-setting proposal, not a claim of pilot consent or
legal advice.

## Simulation and operational data

- Simulation-only readings must remain labeled `simulation`.
- A configured, stale, unavailable, measured, or physically verified source
  must retain a distinct provenance label.
- Command acknowledgements are not proof of irrigation or recovery.
- Recovery requires a subsequent valid reading.

## Proposed retention

| Data | Default software setting | Pilot decision required |
| --- | --- | --- |
| Digital-twin telemetry | 90 days | Confirm 90-day limit or an approved alternative |
| Camera/media records | 30 days | Confirm file and database deletion together |
| Recommendation feedback | 180 days when consented; otherwise references-only behavior | Confirm consent and evaluation purpose |
| Audit logs | Tenant database policy plus existing backup policy | Confirm immutable/evidentiary retention period |

The settings are runtime defaults and must not be represented as customer
approval. Retention cleanup must be tested against the active database and
media storage.

## Proposed export and deletion terms

- Evidence reports are tenant-scoped JSON exports.
- Export availability requires `audit.read`; workflow changes require the
  appropriate operational permission.
- Exported files remain sensitive operational evidence after download.
- Tenant deletion, record correction, and user removal require role approval,
  an audit event, and a backup/recovery review.
- Deletion requests must distinguish live database deletion, backup retention,
  audit evidence retention, and offsite copies.

## Required pilot participants

Record names or roles, UTC date, and explicit decisions for:

- primary operator
- supervisor
- tenant administrator
- privacy/data owner
- deployment owner
- backup/recovery owner

The agreement must cover retention periods, export recipients, deletion
requests, backup retention, incident notification, data region, and whether
simulation-only pilot data may leave the approved environment.

## Acceptance record

Do not check the plan item until the pilot participants have approved all
applicable terms and the approval is stored in the project evidence record.
