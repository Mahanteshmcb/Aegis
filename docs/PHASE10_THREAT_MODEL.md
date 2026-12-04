# Phase 10 Security Review Record

**Scope:** local software authentication, tenant isolation, scene authoring,
uploaded media, audit state, and administrative endpoints.

**Status:** local software review and focused regressions are complete.
Production provider configuration, external penetration review, edge-rate-limit
verification, and live HTTPS/TLS evidence remain outside this workspace.

## Identity and session trust

- Access and refresh tokens are distinct and persisted as hashed sessions.
- Refresh token rotation is single-use and session families can be revoked.
- Access claims require a live, matching, non-revoked session.
- Account-scoped login and refresh attempt limits are stored using keyed hashes.
- Browser access/refresh tokens use HttpOnly cookies; mutation requests use a
  readable double-submit CSRF cookie/header. Cookie-backed identity, refresh,
  logout, and CSRF rejection/acceptance have focused regression coverage.
- The browser restores an in-memory session from the rotated HttpOnly cookies
  after a hard reload. Same-origin Secure cookie behavior still requires a
  deployed browser test.

## Password reset and signup

- Password reset requests return the same response for existing and missing
  accounts. The local endpoint records an audit intent for existing users but
  does not send a reset link or accept a password reset in the request.
- Public signup forces the `viewer` role in development.
- Public signup is rejected in production mode.
- Production bootstrap credentials create the first administrator only once;
  startup does not reset an existing administrator.

## Tenant isolation

- Estate, estate-node, scene-entity, digital-twin, and operational APIs must
  scope reads and mutations to the authenticated tenant.
- Cross-tenant estate-node updates and deletes must return not-found rather
  than reveal that another tenant owns the object.
- Scene layout edits do not emit device commands and cannot mutate canonical
  operational configuration.
- Administrative actions remain permission-gated and audit records retain the
  tenant and actor context.
- Production Socket.IO connections require a persisted access session.
  Delivery rechecks tenant membership and session status. Scene and telemetry
  playback events use authenticated tenant rooms.

## Upload and media review

- Camera and media uploads are denied when the demo mode uses ephemeral storage.
- Upload limits and partial-cleanup behavior are implemented in the storage
  upload path and covered by focused failure tests.
- Persistent object storage, malware scanning, backup restore, and provider
  quota verification remain required before production media activation.

## Unresolved Phase 10 gates

- Deployed same-origin HTTPS cookie acceptance.
- Provider-edge trusted-proxy and global/IP rate limits.
- HTTPS, secret-manager, database-role, and managed-database verification.
- External security review and verified provider-edge controls.
- Clean container builds and CI green evidence; local Python and npm dependency
  audits currently report no known vulnerabilities.
- Persistent backup storage and restored-database drills.
