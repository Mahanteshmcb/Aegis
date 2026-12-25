# Aegis Software Deployment Guide

**Date:** November 29, 2026
**Version:** 1.1
**Status:** Private B2B simulation pilot selected. Staging acceptance is pending.

---

## Overview

Aegis models an estate's zones, devices, and operating workflows. The first
pilot lets a facilities team rehearse and audit simulated operations in a
private browser app.

**System Components:**

- FastAPI Backend (async REST + gRPC integration)
- PostgreSQL Database (with SQLAlchemy ORM + Alembic migrations)
- Next.js Frontend (TypeScript + Tailwind CSS)
- Solidity Smart Contracts (blockchain audit trail)
- Vryndara gRPC Kernel (orchestration + AI)

## Free-tier simulation demo (not production)

The earlier public-demo experiment used:

- **[Firebase Hosting Spark](https://firebase.google.com/pricing)** serves only
  the statically exported Next.js frontend. The frontend is built with
  `NEXT_STATIC_EXPORT=true` and the deployed API's `NEXT_PUBLIC_API_URL`.
- **[Render Free](https://render.com/docs/free)** runs the FastAPI container
  and applies Alembic migrations when the service starts.
- **[Neon Free](https://neon.com/pricing)** provides PostgreSQL. Use its pooled
  connection string and choose a database region close to the Render service.

This topology is for demonstrations with non-sensitive simulated data, not a
production SLA. Render explicitly says Free services are not for production:
the API sleeps after 15 minutes without inbound traffic, may take about a
minute to wake, has an ephemeral filesystem, and is subject to monthly usage
limits. Render may also suspend a free service for unusually high outbound
traffic, including calls to an external database. Neon Free has strict compute,
storage, transfer, history, and snapshot limits, scales to zero, and does not
include scheduled backups. Provider free-tier terms and quotas can change;
check the linked plans before deployment. See also the
[Next.js static export requirements](https://nextjs.org/docs/pages/building-your-application/deploying/static-exports).
Do not promise continuous real-time availability, durable media, backups, or
recovery on this stack.

Render's filesystem loses uploaded files on restart, redeploy, and idle
shutdown. This deployment therefore disables camera-media uploads and remains
simulation-only; do not enable them unless persistent object storage is added
and tested. No production secrets or provider credentials belong in the
repository or in chat.

The split `web.app` and `onrender.com` origins cannot complete the app's
browser CSRF flow. The browser exposes the host-only CSRF cookie to frontend
code only on the cookie's host. CORS can permit the request header but cannot
make that cookie readable from the Firebase origin. Use a public walkthrough
with synthetic data and the same-origin topology below for interactive access.

## Private B2B pilot topology

Use one private Linux VM and one tenant for the first facilities or estate
pilot. Run Next.js, a single FastAPI process, and a one-shot Alembic job from
the Compose configuration. Use PostgreSQL with distinct runtime and migrator
roles. The Compose database uses a local persistent volume. Managed PostgreSQL
may be used when the project has a provisioned database service and approved
network access. Assign an operator responsible for access, upgrades, backups,
and incident response. A customer can run the same topology on its own VM
with its own hostname, certificate, and operational owner.

1. Keep the host reachable only through the pilot network or VPN. Terminate
   TLS at a host reverse proxy for one hostname, for example
   `https://pilot.example.com`. Forward `/api/` and `/socket.io/` to
   `127.0.0.1:8001`, including WebSocket upgrades. Forward the remaining
   application paths to `127.0.0.1:3000`. Forward the configured pilot host,
   accept forwarding headers only from trusted hops, and redirect HTTP to
   HTTPS at the proxy. Compose binds both application ports to loopback.
2. Set `NEXT_PUBLIC_API_URL` to the same HTTPS origin when building the frontend.
   Set `CORS_ORIGINS=["https://pilot.example.com"]` and
   `AEGIS_ALLOWED_HOSTS=["pilot.example.com","127.0.0.1"]`. The loopback
   entry allows the container's readiness probe. Serve the UI and API
   under the exact same hostname so the browser can read the CSRF cookie
   while the access and refresh cookies stay HttpOnly.
3. Provision role grants with the PostgreSQL steps below before running
   migrations. Inject `DATABASE_URL`, `MIGRATION_DATABASE_URL`, the signing
   secret, and initial administrator credentials from the host's secret
   manager. Build the images and run the migration job before starting the
   API. After bootstrap, remove the temporary administrator variables and
   recreate the backend. Confirm the named administrator still signs in.
4. Verify HTTP redirect, public proxy routing, health/readiness, simulation
   mode, cookie login, session refresh, a CSRF-protected scene edit, audit
   history, and logout from a browser using the pilot hostname. Run the
   simulation walkthrough below as an operator, then verify viewer
   restrictions with a separate named account.
5. Before inviting the pilot team, exercise backup recovery, application
   restart and rollback, edge request limits, and representative load.
   Record the tested build, VM location, operator, recovery objectives,
   and the evidence for each acceptance check in the release record.

The local Chrome drill used a loopback HTTPS proxy with a temporary
certificate, the production Next.js build, and a disposable PostgreSQL
database. It verified sign-in, Secure/HttpOnly session cookies, CSRF denial
and success, restoration of the authenticated scene after a hard reload,
bookmark persistence, and logout. Pilot certificate trust, proxy forwarding
and rate limits, and concurrent WebSocket clients need staging evidence.

The [NGINX pilot configuration](../deploy/nginx/aegis-pilot.conf) is ready
for a dedicated VM that receives pilot VPN connections directly. Set the
pilot hostname and certificate paths, and validate the complete host
configuration before reloading NGINX. The limits cover API requests and
WebSocket handshakes, with one bucket per socket peer and one aggregate
bucket per proxy. Set the rates for the pilot's measured load and account for
users sharing a VPN gateway. If another ingress sits in front of this proxy,
configure the exact trusted ingress addresses and verify the resulting client
identity before relying on the per-IP limit. [NGINX request limit reference](https://nginx.org/en/docs/http/ngx_http_limit_req_module.html).

The isolated proxy drill passed and is configured in CI with `--network none`.
Mock loopback upstreams exercise fixture TLS, canonical redirects, replacement
of untrusted forwarding headers, a WebSocket handshake and frame, both 429
limits at reduced fixture rates, and JSON logs without request queries or
authorization values.

### Repeatable simulation-only demonstration

Use the local simulation environment for a repeatable walkthrough; do not enable
physical-control or Arduino gateway settings for this scenario.

1. Start the backend and frontend using the local development instructions.
   Confirm the health endpoint reports simulation-only mode and the frontend
   header shows the same execution mode.
2. Sign in with an authorized local account. Review site zones and device
   inventory, then open the 3D scene to inspect filters, layers, selected-device
   details, and simulation/source labels.
3. Use the Audit Logs page to review existing local events. Separately, the
   integration regression generates a deterministic sensor reading, threshold
   alert and recovery in its isolated test database. It also exercises an
   uncommissioned command denial, confirmation, a simulated command, rate
   limiting, and stop.
4. The robot regression covers simulated task status, timeout, and audit
   behavior; role regressions cover zone-write and tenant-scoped device-zone
   assignment permissions. Test-created data is isolated and will not appear in
   the running demo database.
5. Run the full repeatable backend walkthrough from the repository root:

   ```powershell
   python -m pytest -q tests/test_phase9_integrated_flow.py tests/test_phase9_robot_lifecycle.py tests/test_roles_and_zone_geometry.py
   ```

   These automated checks are the deterministic data-generation and safety
   evidence for the walkthrough. The UI inspection uses the running demo's own
   inventory and audit state; test-created data remains isolated. The checks do
   not prove physical-device behavior or production-provider availability.

**Deployment Target Environments:**

- Development (local, SQLite, mocked services)
- Staging (Docker, PostgreSQL, integrated systems)
- Production (Kubernetes, PostgreSQL HA, full monitoring)

---

## Pre-Deployment Checklist

### System Requirements

#### Development / Staging

- **OS:** Linux (Ubuntu 20.04+), macOS 12+, or Windows 10+ (WSL2)
- **Python:** 3.10.20 (required for web3/eth_abi compatibility)
- **Node.js:** 22 or newer for local frontend development. CI and the frontend
  image use Node.js 24.
- **PostgreSQL:** 16 for the bundled Compose and CI environments.
- **Docker:** 20.10+ (recommended for containerization)

#### Production

- **Host:** A private Linux VM with Docker Compose v2 and a TLS reverse proxy.
- **PostgreSQL:** A supported release with persistent storage and separate
  migration and runtime identities. Compose uses PostgreSQL 16.
- **Access:** A pilot network or VPN, a trusted certificate, and a place to
  store encrypted backups and deployment secrets.

### Pre-Flight Checks

```bash
# Verify Python version
python --version  # Should be 3.10.20

# Verify Node.js version
node --version  # Should be 18.0.0+

# Verify PostgreSQL connectivity (for staging/production)
psql -h localhost -U postgres -d postgres -c "SELECT version();"

# Verify Docker (if using containers)
docker --version
docker-compose --version
```

---

## Installation Steps

### Step 1: Clone Repository & Environment Setup

```bash
# Start from the root of your Aegis checkout.

# Create Python virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install Python dependencies
pip install -r backend/requirements.txt
pip install -r ai/requirements.txt

# Verify installation
python -c "import fastapi, sqlalchemy, web3; print('✅ Core dependencies installed')"
```

### Step 2: Database Setup

#### Development (SQLite)

```bash
# No additional setup needed - SQLite creates database automatically
# Test database will be created as ./test.db during testing
```

#### Staging / Production (PostgreSQL)

```bash
# Run these commands in psql as a database administrator. Set each password
# through psql's hidden prompt; do not place secrets in shell history.
psql -U postgres -d postgres
```

```sql
CREATE ROLE aegis_migrator LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
  NOREPLICATION NOBYPASSRLS;
CREATE ROLE aegis_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
  NOREPLICATION NOBYPASSRLS;
CREATE DATABASE aegis_db OWNER aegis_migrator;
\password aegis_migrator
\password aegis_app
\connect aegis_db
REVOKE CONNECT, TEMPORARY ON DATABASE aegis_db FROM PUBLIC;
GRANT CONNECT ON DATABASE aegis_db TO aegis_migrator, aegis_app;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO aegis_migrator;
GRANT USAGE ON SCHEMA public TO aegis_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO aegis_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO aegis_app;
ALTER DEFAULT PRIVILEGES FOR ROLE aegis_migrator IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO aegis_app;
ALTER DEFAULT PRIVILEGES FOR ROLE aegis_migrator IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO aegis_app;
```

Set distinct managed-database URLs in the deployment secret manager. URL-encode
password characters as required by the URI format:

```bash
export DATABASE_URL="postgresql://aegis_app:<URL-encoded-password>@<host>:5432/aegis_db"
export MIGRATION_DATABASE_URL="postgresql://aegis_migrator:<URL-encoded-password>@<direct-host>:5432/aegis_db"
export SQLALCHEMY_ECHO="false"  # Disable SQL query logging in production

# Run database migrations from the repository root
alembic -c backend/alembic.ini upgrade head
```

### Step 3: Environment Configuration

```bash
# Create .env file in project root
cat > .env << 'EOF'
# Backend Configuration
ENVIRONMENT=prod
DEBUG=false
SERVER_HOST=0.0.0.0
SERVER_PORT=8001

# Database
DATABASE_URL=postgresql+psycopg2://aegis_app:<URL-encoded-runtime-password>@postgres:5432/aegis_db
MIGRATION_DATABASE_URL=postgresql+psycopg2://aegis_migrator:<URL-encoded-migrator-password>@postgres:5432/aegis_db
SQLALCHEMY_ECHO=false

# JWT Configuration
JWT_SECRET_KEY=<generate-a-unique-secret-of-at-least-32-characters>
JWT_ALGORITHM=HS256
JWT_ACCESS_TOKEN_EXPIRE_MINUTES=15
JWT_REFRESH_TOKEN_EXPIRE_DAYS=7

# CORS
CORS_ORIGINS=["https://pilot.example.com"]
AEGIS_ALLOWED_HOSTS=["pilot.example.com","127.0.0.1"]
CORS_ALLOW_CREDENTIALS=true
CORS_ALLOW_METHODS=["GET","POST","PUT","PATCH","DELETE","OPTIONS"]
CORS_ALLOW_HEADERS=["Authorization","Content-Type","Accept","X-Requested-With","X-CSRF-Token"]
NEXT_PUBLIC_API_URL=https://pilot.example.com

# PostgreSQL and one-time initial administrator (remove bootstrap values after first startup)
POSTGRES_DB=postgres
POSTGRES_USER=aegis_bootstrap
POSTGRES_PASSWORD=<unique-database-bootstrap-password>
AEGIS_BOOTSTRAP_ADMIN_EMAIL=<initial-administrator-email>
AEGIS_BOOTSTRAP_ADMIN_PASSWORD=<unique-password-of-at-least-16-characters>

# Vryndara Integration
VRYNDARA_HOST=localhost
VRYNDARA_PORT=50051
VRYNDARA_TIMEOUT=5
VRYNDARA_FALLBACK_ENABLED=true

# Blockchain
BLOCKCHAIN_NETWORK=http://127.0.0.1:8545
BLOCKCHAIN_CONTRACT_ADDRESS=0x...  # Deploy and set after contract deployment
BLOCKCHAIN_PRIVATE_KEY=your-private-key  # Secure storage recommended

# Email (for password resets)
SMTP_SERVER=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=your-email@gmail.com
SMTP_PASSWORD=your-app-password

# Logging
LOG_LEVEL=INFO
LOG_FORMAT=json
EOF

# Source environment
export $(cat .env | xargs)
```

### Step 4: Backend Deployment

```bash
# Install backend dependencies
pip install -r backend/requirements.txt

# Run database migrations
cd backend
alembic upgrade head

# Start backend server
uvicorn main:app --host 0.0.0.0 --port 8001 --reload

# In production, use:
# gunicorn -w 4 -k uvicorn.workers.UvicornWorker main:app --bind 0.0.0.0:8001
```

**Expected Output:**

```
INFO:     Uvicorn running on http://0.0.0.0:8001
INFO:     Application startup complete
```

### Step 5: Frontend Deployment

```bash
# Install Node.js dependencies
cd frontend
npm install

# Build for production
npm run build

# Start frontend (development)
npm run dev  # Runs on http://localhost:3000

# Start frontend (production)
npm start    # Serves the preceding Next.js production build
```

### Step 6: Blockchain Deployment

```bash
# Install Hardhat dependencies
cd blockchain
npm install

# Compile smart contracts
npx hardhat compile

# Deploy to local network
npx hardhat run scripts/deploy.js --network localhost

# Deploy to testnet (e.g., Sepolia)
npx hardhat run scripts/deploy.js --network sepolia

# Update CONTRACT_ADDRESS in .env with deployed contract
```

### Step 7: Verify Deployment

```bash
# Liveness and readiness probes
curl http://localhost:8001/api/v1/health/live
curl http://localhost:8001/api/v1/health/ready

# Optional dependency diagnostics
curl http://localhost:8001/api/v1/health

# Test authentication endpoint
curl -X POST http://localhost:8001/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"<initial-admin-email>","password":"<initial-admin-password>"}'

# Test sensor endpoint
curl http://localhost:8001/api/v1/sensors \
  -H "Authorization: Bearer YOUR_JWT_TOKEN"
```

---

## Docker Deployment

### Option 1: Docker Compose (All-in-One)

```bash
# Create an untracked .env.production from the configuration example above. Generate
# unique database, administrator, and JWT secrets; never commit this file.
# URL-encode the database password when placing it in DATABASE_URL.

# Validate required compose variables before building or starting.
docker compose --env-file .env.production config --quiet

# First install only. Use the PostgreSQL setup SQL above in this psql session
# to add the migrator and runtime roles and create aegis_db.
docker compose --env-file .env.production up -d --wait postgres
docker compose --env-file .env.production exec postgres psql -U aegis_bootstrap -d postgres

# Build clean images and start the simulation-only deployment.
docker compose --env-file .env.production build
docker compose --env-file .env.production up -d --wait
docker compose --env-file .env.production ps
```

The Compose file requires explicit database credentials, a strong JWT secret,
HTTPS CORS origins, and a JSON array of accepted API hostnames. PostgreSQL is
internal to the Compose network and starts before the migration job; the backend
waits until Alembic succeeds, so a failed migration prevents API startup. Use
separate runtime and migrator credentials in the pilot. On an
empty database, set both
`AEGIS_BOOTSTRAP_ADMIN_EMAIL` and `AEGIS_BOOTSTRAP_ADMIN_PASSWORD`; after
successful first startup, remove those one-time bootstrap values from the
environment. Startup never resets an existing administrator password and
rejects the known local-demo credential if it is still present in the database.
The initial administrator address must pass the user profile's email validation.
The first production startup creates the initial tenant, administrator, and
synthetic inventory in one transaction. A failed seed rolls back that
transaction. On restart, an existing tenant keeps its inventory, including
renames and deletions. Use a clean, migrated database to initialize pilot
demo data.
TLS must be enforced at the hosting edge: the API validates Host headers but
does not issue HTTPS redirects, avoiding redirect loops behind TLS-terminating
proxies. Configure the provider to redirect HTTP to HTTPS, and put a Compose
deployment behind a TLS-terminating reverse proxy before public exposure.
The session-family rollout requires users to sign in again: refresh tokens
issued before migration `0031_session_family_id` were not persisted and cannot
be safely rotated.
Authentication throttling is persisted in PostgreSQL: 10 sign-in attempts per
account per 15 minutes and 30 refreshes per session family per minute. Login
bucket keys are HMACed with the JWT secret; successful login clears that
account's bucket. These limits do not replace provider-edge IP/global limits.
The API does not trust `X-Forwarded-For` for throttling, so configure edge
limits with the hosting provider's verified proxy settings.
Compose runs the API and migration job as the image's unprivileged `aegis`
user and the frontend as Node's unprivileged `node` user. It also drops Linux
capabilities and prevents privilege escalation for those services. The API's
`/app/storage` directory remains writable for configured media handling.

For managed PostgreSQL, use `MIGRATION_DATABASE_URL` with a role that owns the
schema and `DATABASE_URL` with a runtime role that has no DDL privileges. Grant
the runtime role only database connect, schema usage, and table/sequence access
needed for application DML. Set default privileges for the migration role so
new migration-created objects receive the same runtime grants. The migration
URL is removed from the Render API process after startup migrations complete.

If an existing Compose deployment uses PostgreSQL 14, take a logical backup
and restore it into a separate PostgreSQL 16 cluster before switching the
application URLs. PostgreSQL major versions use different data formats, so
the old data volume must stay with its original server for the migration and
rollback window. [PostgreSQL versioning policy](https://www.postgresql.org/support/versioning/).
After applying migrations, run the catalog verifier from the pilot network
using three protected PostgreSQL service aliases for the same database.
Configure the aliases with the credentials actually supplied to the API,
migration job, and backup job, and use the approved TLS verification settings.
The verifier reports named checks and their results without printing
connection details. [PostgreSQL connection service files](https://www.postgresql.org/docs/16/libpq-pgservice.html).

```bash
PGSERVICE=aegis-pilot-runtime python scripts/verify_postgres_role.py runtime
PGSERVICE=aegis-pilot-migrator python scripts/verify_postgres_role.py migrator
PGSERVICE=aegis-pilot-backup python scripts/verify_postgres_role.py backup
```

The checks cover elevated role membership, the deployed schema, migrator
ownership, runtime DML and sequence grants, and backup read access. The
runtime and backup identities must lack database and schema creation,
temporary table access, and excess grants on application tables and sequences.
Retain the three passing reports in the staging release record. Repeat the
checks after any grant or role membership change.

#### Deploying the approved pilot images

Load `deploy/compose.pilot.yml` after the base Compose file on the pilot
host. Set `AEGIS_PILOT_BACKEND_REPOSITORY` and
`AEGIS_PILOT_FRONTEND_REPOSITORY` to the approved registry repositories.
Set the corresponding `AEGIS_PILOT_BACKEND_DIGEST` and
`AEGIS_PILOT_FRONTEND_DIGEST` values to the 64 hexadecimal digits of the
staging-tested SHA-256 digests. The migration job and API use the same
backend image. The override removes the local build definitions. [Docker Compose merge behavior](https://docs.docker.com/reference/compose-file/merge/#reset-value).

Set `AEGIS_PILOT_MEDIA_DIR` to the existing directory on the approved
durable media filesystem. Set `AEGIS_PILOT_HEARTBEAT_DIR` to an existing
dedicated directory containing the backup heartbeat. Point the backup job's
`AEGIS_BACKUP_HEARTBEAT_PATH` at `.aegis-backup-last-success` in that host
directory and keep backup archives outside it. Confirm the unprivileged API
user can read the heartbeat and access the media directory. It mounts the
heartbeat directory read-only. The base pilot setting keeps media uploads
and physical control disabled.

```bash
docker compose --env-file .env.production -f docker-compose.yml -f deploy/compose.pilot.yml config --quiet
docker compose --env-file .env.production -f docker-compose.yml -f deploy/compose.pilot.yml pull backend migrate frontend
docker compose --env-file .env.production -f docker-compose.yml -f deploy/compose.pilot.yml up -d --wait --no-build
```

Load environment values through the approved secret manager and record the
tested environment and digests in the release record. Validate the actual
storage mounts, backup heartbeat, and image pull on the pilot host.

#### Workstation-only production stack

Use `deploy/compose.local.yml` to run the production configuration on the
local Docker host. The stack publishes NGINX on loopback ports 80 and 443.
NGINX serves the frontend and API from one origin at `https://aegis.localhost`.
PostgreSQL stays on the internal Compose network. Set `NEXT_PUBLIC_API_URL` to that
origin, set `CORS_ORIGINS=["https://aegis.localhost"]`, and set
`AEGIS_ALLOWED_HOSTS=["aegis.localhost","127.0.0.1"]`. The latter also permits
the API container's local readiness probe.

Set `AEGIS_LOCAL_TLS_DIR` to a protected directory containing `pilot.crt`
and `pilot.key` for `aegis.localhost`. Give the certificate a DNS subject
alternative name of `aegis.localhost`. Use the issuing CA with
`scripts/probe_pilot.py --ca-file` or trust it in the local browser for
interactive use. Keep the key in the protected directory. Set
`AEGIS_PILOT_MEDIA_DIR` to an existing local media directory. The
simulation-only flags continue to disable physical outputs and media uploads.

The customer workstation installer creates a unique local CA for each
installation and discards its signing key after issuing the localhost
certificate. Trust is an explicit, per-user action; the Windows manager shows
the CA's SHA-256 fingerprint and can add or remove only that certificate in
the current user's root store. Do not distribute the local CA or use it for
remote clients.

Use the production values and separate database roles from the Compose
setup above. Store the local environment file outside source control and
restrict it to the operating account. The following examples assume an
explicit `.env.production` path in a protected checkout.

```bash
docker compose --env-file .env.production -f docker-compose.yml -f deploy/compose.local.yml config --quiet
docker compose --env-file .env.production -f docker-compose.yml -f deploy/compose.local.yml up -d --wait postgres
# On a fresh database, apply the role setup above before starting the application.
docker compose --env-file .env.production -f docker-compose.yml -f deploy/compose.local.yml up -d --build --wait
python scripts/probe_pilot.py https://aegis.localhost --ca-file /path/to/local-ca.pem
```

After the initial administrator signs in, remove the bootstrap variables
from the protected environment and recreate the backend using Compose. The
local overlay restarts the edge when Compose updates its upstream services.
Keep Docker running
under the local operator account for the agreed availability window. If
using a private pilot network later, use the private-host topology above and
verify its hostname, certificates, and network separately. [Docker Compose startup order](https://docs.docker.com/compose/how-tos/startup-order/).

### Public-domain HTTPS for remote users

This is a separate host deployment, not a setting for the workstation ZIP.
The ZIP is loopback-only and serves `aegis.localhost`, which is not a public
domain and cannot receive a public ACME certificate. Do not publish its local
CA or private key.

For an intentionally remote deployment, use a domain you control and point
its DNS records to the host. Obtain a certificate from a publicly trusted
ACME service (such as Let's Encrypt) or your organization's managed public
trust service. Configure the host NGINX
[pilot template](../deploy/nginx/aegis-pilot.conf) with the exact hostname and
the issuer-provided full certificate chain and private-key paths. Keep the
private key outside the repository, ZIP, container images, and customer data
bundle; restrict host permissions and configure automated renewal with a
validated NGINX reload hook. Keep the application's backend and frontend
upstreams bound to loopback and expose only the TLS-terminating edge.

Build the frontend with `NEXT_PUBLIC_API_URL` set to
`https://<your-domain>`, and set `CORS_ORIGINS` and `AEGIS_ALLOWED_HOSTS` to
that same exact hostname. Preserve the template's HTTP-to-HTTPS redirect, TLS
settings, and rate limits. Verify
DNS, certificate chain and renewal, host-header rejection, same-origin login
and CSRF behavior, health endpoints, and proxy limits from outside the host.
Run `python scripts/probe_pilot.py https://<your-domain>` without a private
CA override to verify normal public trust.

The repository currently describes a private simulation pilot, and its
staging acceptance and customer-launch gates remain pending. These TLS
building blocks are not approval to expose Aegis publicly or a claim of
production readiness; complete the documented pilot, recovery, security, and
operational acceptance checks before enabling remote access.

### Option 2: Kubernetes Deployment

```bash
# Create Kubernetes manifests directory
mkdir -p k8s

# Create deployment manifest
cat > k8s/deployment.yaml << 'EOF'
apiVersion: apps/v1
kind: Deployment
metadata:
  name: aegis-backend
spec:
  replicas: 3
  selector:
    matchLabels:
      app: aegis-backend
  template:
    metadata:
      labels:
        app: aegis-backend
    spec:
      containers:
      - name: backend
        image: aegis-backend:1.0
        ports:
        - containerPort: 8001
        env:
        - name: DATABASE_URL
          valueFrom:
            secretKeyRef:
              name: aegis-secrets
              key: database-url
        - name: JWT_SECRET_KEY
          valueFrom:
            secretKeyRef:
              name: aegis-secrets
              key: jwt-secret
        resources:
          requests:
            memory: "256Mi"
            cpu: "250m"
          limits:
            memory: "512Mi"
            cpu: "500m"
EOF

# Deploy to Kubernetes
kubectl apply -f k8s/deployment.yaml
```

---

## Configuration Management

### Environment Variables

| Variable                                     | Default                   | Purpose                                                                                                        |
| -------------------------------------------- | ------------------------- | -------------------------------------------------------------------------------------------------------------- |
| `ENVIRONMENT`                              | `dev`                   | Deployment environment (`dev`, `test`, or `prod`)                                                        |
| `DEBUG`                                    | `false`                 | Enable debug logging; must be false in production                                                              |
| `SERVER_HOST`                              | `127.0.0.1`             | Server bind address                                                                                            |
| `SERVER_PORT`                              | `8001`                  | Server port                                                                                                    |
| `DATABASE_URL`                             | `sqlite:///./aegis.db`  | SQLite for local development; PostgreSQL is required in production                                             |
| `MIGRATION_DATABASE_URL`                   | unset                     | Direct PostgreSQL URL for schema migrations; use a schema-owner role and do not expose it to the running API   |
| `AEGIS_ALLOWED_HOSTS`                      | `["*"]`                 | Explicit API Host header allowlist required in production; include the API domain and local health-check hosts |
| `AEGIS_DB_POOL_SIZE`                       | `3`                     | Base PostgreSQL connections per process                                                                        |
| `AEGIS_DB_MAX_OVERFLOW`                    | `2`                     | Maximum extra PostgreSQL connections per process                                                               |
| `AEGIS_DB_POOL_TIMEOUT_SECONDS`            | `10`                    | Maximum wait for a pooled database connection                                                                  |
| `AEGIS_DB_POOL_RECYCLE_SECONDS`            | `300`                   | Recycle PostgreSQL connections after this many seconds                                                         |
| `JWT_SECRET_KEY`                           | Development placeholder   | Production must provide a unique secret of at least 32 characters                                              |
| `CORS_ORIGINS`                             | Localhost origins         | Production must provide explicit HTTPS origins                                                                 |
| `NEXT_PUBLIC_API_URL`                      | `http://localhost:8001` | Public HTTPS API origin embedded in the frontend at image build time                                           |
| `AEGIS_BOOTSTRAP_ADMIN_EMAIL`              | unset                     | Optional one-time first-admin email for an empty production database                                           |
| `AEGIS_BOOTSTRAP_ADMIN_PASSWORD`           | unset                     | Optional one-time first-admin password (minimum 16 characters)                                                 |
| `AEGIS_PHYSICAL_CONTROL_ENABLED`           | `false`                 | Explicitly allow commands through configured physical adapters; each physical device must also be commissioned |
| `AEGIS_DIGITAL_TWIN_MEDIA_UPLOADS_ENABLED` | `true`                  | Disable uploads when deployment storage is ephemeral; the free Render Blueprint sets this to `false`         |
| `AEGIS_DIGITAL_TWIN_MEDIA_PERSISTENT_STORAGE` | `false`              | Explicitly declare durable media storage before enabling production camera uploads |
| `AEGIS_BACKUP_HEARTBEAT_PATH`              | unset                     | Optional shared heartbeat file written after each successful encrypted PostgreSQL backup; stale or missing heartbeats appear in admin health |
| `VRYNDARA_HOST`                            | `localhost`             | Vryndara kernel host                                                                                           |
| `VRYNDARA_PORT`                            | `50051`                 | Vryndara kernel port                                                                                           |
| `BLOCKCHAIN_NETWORK`                       | `http://127.0.0.1:8545` | Blockchain RPC endpoint                                                                                        |

### Secrets Management (Production)

```bash
# Using HashiCorp Vault
vault kv put secret/aegis/prod \
  database_url="postgresql://..." \
  jwt_secret="..." \
  blockchain_private_key="..."

# Using AWS Secrets Manager
aws secretsmanager create-secret \
  --name aegis/prod/secrets \
  --secret-string '{"database_url":"...","jwt_secret":"..."}'

# Using Kubernetes Secrets
kubectl create secret generic aegis-secrets \
  --from-literal=database-url="postgresql://..." \
  --from-literal=jwt-secret="..."
```

---

## Post-Deployment Validation

### Automated Test Suite (30 tests)

```bash
# Run complete test suite
pytest tests/test_day59_*.py -v

# Expected output:
# ============================== 30 passed in X.XXs ==============================
# ✅ E2E Integration: 5/5 PASSED
# ✅ Performance: 11/11 PASSED
# ✅ Security: 14/14 PASSED
```

### Manual Testing

```bash
# 1. Test API endpoints
curl http://localhost:8001/api/v1/health

# 2. Test authentication
JWT=$(curl -X POST http://localhost:8001/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@aegis.local","password":"admin123"}' \
  | jq -r '.access_token')

# 3. Test protected endpoint
curl http://localhost:8001/api/v1/sensors \
  -H "Authorization: Bearer $JWT"

# 4. Test frontend
open http://localhost:3000

# 5. Test blockchain
curl http://localhost:8001/api/v1/audit \
  -H "Authorization: Bearer $JWT"
```

---

## Monitoring & Observability

### Logging Configuration

```python
# backend/logging_config.py
import logging
import json
from pythonjsonlogger import jsonlogger

handler = logging.StreamHandler()
formatter = jsonlogger.JsonFormatter()
handler.setFormatter(formatter)

logger = logging.getLogger("aegis")
logger.addHandler(handler)
logger.setLevel(logging.INFO)
```

### Metrics Collection

The admin-only `/api/v1/health/detailed` response reports request totals,
errors, average latency, recent-process p95 latency, and simulation worker
status. The retention status records completed, partial, and failed runs.
Partial and failed runs preserve the age of the most recent fully completed
run. A new API process reports `not_run` until its retention job runs.
When the robot queue is available, the response reports the measured pending
and active counts, including zero. A failed queue query reports
`robot_task_queue_status: unavailable` and null counts. A configured backup
heartbeat reports `failed` if its timestamp is in the future. A valid
heartbeat older than 26 hours reports `stale`.

HTTP counters and worker timing are process-local. Use shared collection
to aggregate evidence across workers and retain the database, queue, storage,
and backup health measurements. The shared collector and alert delivery
still need staging verification.

To collect one detailed-health sample during a staging drill, use the
pilot probe from the pilot network with a short-lived administrator access
token. The command prompts for the token and writes a UTC sample time and
the allowlisted health metrics as JSON.

```bash
python scripts/probe_pilot.py https://pilot.example.com --operations
```

The sample preserves statuses such as queue `unavailable` and backup
`stale` so they can be compared with the collector and alert timestamps.
The one detailed-health request is reported separately from the public
probe timings. During the staging drill, record when the collector receives
the failure, when the configured recipient receives the alert, and when the
alert clears after recovery.

The pilot NGINX configuration writes a separate JSON edge access log with
timestamp, proxy request ID, route category, status, duration, and rate-limit
decision. Ship the edge and application logs to the approved staging
collector. Exercise alert delivery for sustained 5xx responses, a failed
readiness probe, a stale simulation worker, and a missed backup. Retain the
per-source timestamps and identifiers in the incident record.

### Health Checks

```bash
# Liveness probe
curl http://localhost:8001/api/v1/health/live

# Readiness probe
curl http://localhost:8001/api/v1/health/ready

# Deep dependency check
curl http://localhost:8001/api/v1/health
```

---

## Migration and rollback policy

The application PostgreSQL pool defaults to 3 connections plus at most 2
overflow connections per process, with a 10-second checkout timeout,
3-second connection timeout, 5-minute recycle, and pre-ping before reuse.
Compose also bounds DNS resolution attempts in the API container. The total connection ceiling is
`processes × instances × (AEGIS_DB_POOL_SIZE + AEGIS_DB_MAX_OVERFLOW)`;
keep that sum within the database provider's connection limit. SQLite retains
its separate local engine configuration.

Production schema changes are forward-first. Before a release, review the
migration against the old and new application versions, take and verify a
restorable database backup, and use expand-and-contract changes when old and
new versions must overlap. A failed migration must prevent application
startup; inspect `alembic current` and the migration error before taking
recovery action.

Do not automatically downgrade production databases. Several migrations may
be data-destructive or irreversible (for example, revision
`0030_zone_foreign_key_alignment` intentionally has a no-op downgrade). If an
application rollback is needed, use it only when the old application is
compatible with the current schema. Otherwise restore a tested backup or ship
a forward-fix migration. Never run `alembic downgrade base` against production.
`alembic downgrade -1` is for disposable development databases or a reviewed,
backed-up staging database only.

The PostgreSQL drill covers a fresh migration and an upgrade from revision
`0020_device_scene_models`, including a legacy 32-character version column.
Earlier partial-schema recovery coverage uses SQLite. Evaluate other existing
production schemas against an isolated copy before upgrading. Run online
migrations using the migrator role once per release before serving requests.

The local Compose drill used disposable PostgreSQL 16 and the built images.
The API restart preserved an authenticated session. Stopping PostgreSQL
produced readiness 503 and liveness 200. Restarting PostgreSQL restored
readiness and access to that session. A backend image built with the preceding
connection settings also started on the same schema and accepted the session.

To repeat the PostgreSQL release drill, use a disposable PostgreSQL server
and put compatible `pg_dump` and `pg_restore` binaries on PATH. Set
`AEGIS_TEST_POSTGRES_ADMIN_URL` to the disposable instance's admin connection
URL and run `python -m pytest -q tests/test_postgres_release.py` from the
repository root. The tests create and remove their own databases and roles.
They bootstrap the simulation as the runtime role, restore a PostgreSQL
archive into a separate database, and repeat startup without bootstrap
credentials. CI runs the same drill.

### Backup, restore, and incident response

The documented free-tier demo does not have scheduled backups, persistent
media, or a recovery-time/recovery-point guarantee. Do not treat provider
history or snapshots as an application backup. Before any production
deployment, provision an approved backup destination and retention policy,
protect backup encryption keys separately, and test restores on a schedule.
These controls are not provisioned by this repository.

Configure a dedicated PostgreSQL backup login with read access to the Aegis
schema, including new tables created by migrations. Supply its service alias,
service definition and password file through protected configuration. Install
compatible PostgreSQL client tools and OpenSSL 3. Run the scheduled job with
the public backup recipient certificate and a protected destination on durable
storage. The restore operator holds the private key separately.

After creating the restricted `aegis_backup` login and granting it
`CONNECT` on the Aegis database, apply these grants on that database. Set
the default privileges for the role that creates migration objects.

```sql
GRANT USAGE ON SCHEMA public TO aegis_backup;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO aegis_backup;
GRANT SELECT ON ALL SEQUENCES IN SCHEMA public TO aegis_backup;
ALTER DEFAULT PRIVILEGES FOR ROLE aegis_migrator IN SCHEMA public
  GRANT SELECT ON TABLES TO aegis_backup;
ALTER DEFAULT PRIVILEGES FOR ROLE aegis_migrator IN SCHEMA public
  GRANT SELECT ON SEQUENCES TO aegis_backup;
```

```bash
# Run from the checkout with PGSERVICE, PGSERVICEFILE, and PGPASSFILE configured.
python scripts/backup_postgres.py "$AEGIS_BACKUP_DIRECTORY" "$AEGIS_BACKUP_RECIPIENT" --retention-days 30
```

The job streams the dump directly to OpenSSL CMS AES-256-GCM and publishes the
archive only when both processes succeed. Schedule it using the pilot host's
job scheduler and alert on a nonzero exit or a missed backup. Configure
retention on the durable destination and verify that its expiry policy
preserves the agreed recovery window. A daily schedule gives a 24-hour
recovery-point target when every backup completes. Measure recovery time
from the durable destination during the staging drill and record the agreed
target with the operator. The optional retention flag prunes expired
Aegis-named archives only after a new backup and heartbeat are published.
Use a dedicated directory for the archives. [OpenSSL CMS documentation](https://docs.openssl.org/3.5/man1/openssl-cms/).

For the workstation stack, add `deploy/compose.backup.yml` after the local
overlay. Set `AEGIS_LOCAL_BACKUP_DIR` to the archive destination,
`AEGIS_LOCAL_BACKUP_CONFIG_DIR` to a protected directory containing
`pg_service.conf`, `pgpass`, and `recipient.pem`, and
`AEGIS_PILOT_HEARTBEAT_DIR` to the separate heartbeat directory. Set
`AEGIS_BACKUP_RETENTION_DAYS` to the agreed interval. Use the
`aegis-backup` service alias and the internal database hostname `postgres`.
Give the container's `postgres` user read access to the three config
files and write access to the archive and heartbeat directories. Keep
the restore private key with the restore operator.

```bash
docker compose --env-file .env.production -f docker-compose.yml -f deploy/compose.local.yml -f deploy/compose.backup.yml build backup
docker compose --env-file .env.production -f docker-compose.yml -f deploy/compose.local.yml -f deploy/compose.backup.yml run --rm --no-deps --pull never -T backup
```

Start the stack with the same overlays so the API reads the backup
heartbeat. The heartbeat contains only a UTC timestamp. Archive permissions
remain restricted to the backup account. Use the second Compose command as the
daily host scheduler action, with the checkout as its working directory and
the same Compose project name as the running stack. On Windows, run the
task under the account that can access Docker and the protected directories.
Set the trigger to run promptly after a missed start and prevent
overlapping instances. Check the job exit status and the API heartbeat
after the first scheduled execution.

For a restore drill, provision a separate, empty verification database and a
protected PostgreSQL service alias pointing only to that database. Decrypt
the archive to a new file in a private scratch directory on encrypted storage.
Check the decryption exit code before passing the file to PostgreSQL, since
decryption can emit bytes before verifying the authentication tag.

```bash
: "${PGRESTORESERVICE:?Set the service alias for the isolated restore database}"
: "${AEGIS_RESTORE_SCRATCH:?Set a protected scratch directory on encrypted storage}"
drill_dir=$(mktemp -d "$AEGIS_RESTORE_SCRATCH/aegis-restore.XXXXXXXX") || exit 1
trap 'rm -f -- "$drill_dir/drill.dump"; rmdir -- "$drill_dir"' EXIT
openssl cms -decrypt -binary -inform DER -in "$AEGIS_RESTORE_ARCHIVE" \
  -recip "$AEGIS_BACKUP_RECIPIENT" -inkey "$AEGIS_RESTORE_KEY" \
  -out "$drill_dir/drill.dump" &&
pg_restore --single-transaction --exit-on-error --no-owner --no-acl \
  --dbname="service=$PGRESTORESERVICE" "$drill_dir/drill.dump" &&
psql --dbname="service=$PGRESTORESERVICE" -Atc "SELECT version_num FROM alembic_version"
```

Run the commands in a dedicated shell so the scratch cleanup runs when it
exits. Validate the restored revision,
readiness, tenant boundaries, and application reads. The PostgreSQL release
test runs the encrypted backup and restore with disposable data. Provisioning
the staging destination, scheduler, lifecycle policy, and alerts remains a
deployment task.

For a suspected compromise or unsafe deployment:

1. Declare an incident and identify the affected service, tenant, time window,
   and operator. If physical integrations are enabled, suspend device control
   using the approved deployment control and verify that new commands are
   denied; do not rely on the UI alone.
2. Contain exposure at the provider/network boundary, revoke affected sessions
   and credentials, and rotate secrets through the secret manager. Do not paste
   tokens, database URLs, or raw customer data into tickets or chat.
3. Preserve application, provider, and audit records with timestamps and
   request/correlation IDs. Restrict access to evidence; do not clear logs or
   alter audit rows during triage.
4. Restore service only from a reviewed release and a verified clean backup.
   Validate readiness, tenant isolation, and command denial before restoring
   normal operator access.
5. Record the impact, containment, recovery evidence, and follow-up actions in
   the organization's incident process. Escalate provider outages to the
   provider; this demo topology has no Aegis on-call or SLA commitment.

### Container Rollback (Kubernetes)

```bash
# Check rollout history
kubectl rollout history deployment/aegis-backend

# Rollback to previous deployment
kubectl rollout undo deployment/aegis-backend

# Rollback to specific revision
kubectl rollout undo deployment/aegis-backend --to-revision=1
```

---

## Troubleshooting

### Common Issues & Solutions

| Issue                      | Symptoms                                        | Solution                                                        |
| -------------------------- | ----------------------------------------------- | --------------------------------------------------------------- |
| Database connection failed | `sqlalchemy.exc.OperationalError`             | Verify DATABASE_URL, check PostgreSQL running                   |
| JWT validation failed      | `401 Unauthorized`                            | Check JWT_SECRET_KEY matches, verify token format               |
| Blockchain not responding  | Health check shows `blockchain: disconnected` | Ensure Ethereum node is running on port 8545                    |
| Vryndara kernel timeout    | `TimeoutError in gRPC call`                   | Check VRYNDARA_HOST and VRYNDARA_PORT, verify kernel is running |
| CORS errors in frontend    | Browser shows CORS error                        | Update CORS_ORIGINS in .env, restart backend                    |
| Out of memory              | Container exits with OOM error                  | Increase memory limits in Docker/Kubernetes                     |

### Logs

```bash
# Backend logs
docker logs aegis_backend

# Frontend logs
npm logs  # Check console output

# Database logs
docker logs aegis_postgres
```

---

## Maintenance

### Regular Tasks

- **Daily:** Monitor health check endpoint, review error logs
- **Weekly:** Review performance metrics, check for security updates
- **Monthly:** Database backup, dependency updates, security audit

### Updates & Patches

```bash
# Update Python dependencies
pip install --upgrade -r backend/requirements.txt

# Update Node.js dependencies
npm update

# Check for security vulnerabilities
python -m pip_audit --requirement backend/requirements.txt
cd frontend && npm audit --omit=dev --audit-level=high

# Update database schema
alembic upgrade head
```

Every pull request runs pinned-backend and locked-frontend dependency audits,
Gitleaks source-secret scanning, and Trivy CRITICAL/HIGH container scans in
CI. Docker CI also plants synthetic `.env` fixtures in the application
build contexts and checks the backend, frontend runtime, and frontend
builder archives with `scripts/verify_image_config.py`. The check walks
each layer and checks image environment and history for known Aegis runtime
settings. Reports include setting names and file paths. Run the same check
against a restricted temporary `docker image save` archive of the release
images and remove the archive after verification.

Any critical or high fixed-available finding
requires a tracked issue, risk/upgrade assessment, a tested patch or a documented
time-bounded exception, and release sign-off. Unfixed upstream findings must
name the affected package/image, exploit or exposure boundary, temporary
mitigation, and target update date; they must not be silently waived.

### Representative performance targets

The initial software release uses these local, reproducible release targets:

| Metric | Target | Evidence required |
| --- | --- | --- |
| API readiness/liveness p95 | `< 500 ms` | 5-minute process and database probe run |
| Ordinary authenticated API p95 | `< 500 ms` | Representative tenant/device/telemetry sample |
| Scene load at declared demo estate | `< 3 s` | 14 zones and 26 assets in a measured browser |
| Scene interaction latency | `< 250 ms` | Repeated desktop pointer/keyboard sample |
| Scene FPS | `>= 30 FPS` | 60-second desktop Chromium sample |
| HTTP success rate | `>= 99%` | Sustained load or soak run |
| HTTP error rate | `< 1%` | Sustained load or soak run |

Targets are thresholds for software evidence, not hardware or network
commissioning guarantees. Any run must record the commit, environment,
tenant/device/telemetry volume, duration, concurrency, database mode, p50/p95,
throughput, error count, CPU/memory, and pass/fail result. Results must not
be inferred from unit tests or a single browser frame.

The November 29 local baseline used the Phase 10 worktree based on
`a855ff6`, Windows/Python 3.13, one FastAPI process using in-process ASGI
requests, and a disposable PostgreSQL 18.6 database. A seeded tenant had 14
zones, 29 digital-twin devices, one legacy sensor reading, and 29 persisted
twin telemetry rows in each complete tick. Telemetry grew from 58 to 8,323
rows. Four concurrent loops made about one request per second each for 300
seconds.

| Endpoint | Requests | p50 | p95 |
| --- | ---: | ---: | ---: |
| Liveness | 285 | 5.71 ms | 9.41 ms |
| Readiness | 285 | 10.11 ms | 20.32 ms |
| Authenticated zone inventory | 285 | 11.55 ms | 25.06 ms |
| Authenticated twin inventory | 285 | 15.37 ms | 54.46 ms |

All 1,140 requests returned HTTP 200 (3.79 requests/s). The app process
used 8.11 CPU seconds and peaked at 340.1 MiB working set. Bootstrap,
cookie login, CSRF denial, refresh, logout, and revoked-session denial
passed in the same run. This establishes the small-estate API baseline.
Staging still needs mature telemetry volume, WebSocket clients, network
and proxy latency, and a longer soak.

The PostgreSQL release test also seeds 101,500 synthetic telemetry samples
and requests the latest 120 history rows after a timestamp cutoff. It checks
the actual SQL plan for the tenant/device/time index. One local run measured
0.098 ms of PostgreSQL execution time for that plan. This measures a single
indexed query without HTTP or concurrent traffic.

Run the read-only smoke check from the pilot network using the approved
hostname and a trusted certificate chain. Pass `--ca-file` if the pilot uses
a private CA. To collect a five-minute HTTP baseline, supply a device ID
from the disposable pilot tenant and enter its short-lived access token
at the terminal prompt.

```bash
python scripts/probe_pilot.py https://pilot.example.com
python scripts/probe_pilot.py https://pilot.example.com --seconds 300 --device-id 5
```

The probe verifies the canonical HTTPS redirect and simulation-only
readiness. The report records the observed HSTS max-age in seconds from the
latest HTTP 200 HTTPS readiness response, with zero indicating an explicit
reset and null indicating that the probe could not read a max-age.
Review this field with the certificate and redirect evidence. [RFC 6797](https://www.rfc-editor.org/rfc/rfc6797.html#section-6.1.1).

The probe records per-endpoint p50/p95, failures, and throughput, with
at most one request per endpoint per second. Compare the report with
concurrent WebSocket, browser, telemetry, CPU, and memory measurements to
complete the staging soak.

The legacy robotics gRPC load tests are skipped by default because they send
robot registration and task requests to the configured service. Set
`AEGIS_RUN_ROBOTICS_LOAD_TESTS=1` only when the target is a dedicated
simulation-only service and physical control is disabled. These tests are not
staging soak evidence and must never target commissioned equipment.

### Staging release evidence record

Do not mark a provider or deployment gate complete without the following
observed evidence. Store the completed record outside source control if it
contains hostnames, account names, certificate identifiers, or incident data.
Never record passwords, private keys, database URLs, or access tokens.

| Field | Required value |
| --- | --- |
| Release | Tagged image/digest and frontend build identifier |
| Environment | Approved hostname, region/data location, and private network/VPN |
| Owner | Named operator, approver, backup owner, and incident owner |
| Objectives | Agreed RPO, RTO, availability window, and backup retention |
| Secrets | Secret-manager name/version, injection evidence, image-layer check, and bootstrap removal |
| TLS | Issued certificate chain, private-CA trust result, canonical redirect, and HSTS observation |
| Database | PostgreSQL release, runtime/migrator/backup role results, migration revision, and pool limits |
| Edge | Forwarded-header trust, per-peer limit, aggregate limit, HTTP 429 evidence, and WebSocket result |
| Monitoring | Collector destination, database/queue/storage/backup checks, and alert delivery timestamp |
| Backup | Scheduled job, encrypted archive destination, restore result, elapsed RTO, and measured RPO |
| Load | p50/p95/error/throughput report, concurrent browser/WebSocket/telemetry load, and resource limits |
| Security | Clean-checkout CI run, independent review, findings, exceptions, and sign-off |

Marking rule:

1. Attach the command, timestamp, operator, and redacted report or screenshot.
2. Verify the deployed build, runtime execution mode, tenant isolation,
   readiness, and simulation-only adapters.
3. Record failures and leave the gate open until rerun evidence passes.
4. Revoke temporary bootstrap credentials and remove test accounts after the
   acceptance walkthrough.

### Pilot participant materials

The public walkthrough uses synthetic estate data in a recording or guided
presentation. Interactive access uses the private pilot and named accounts.

| Capability | Demonstrated scope | Data and evidence |
| --- | --- | --- |
| Estate scene and inventory | Inspect zones, equipment, and site layout. Authorized operators can edit and save the layout. | Planning geometry and model-source labels. Reviewed sample models and placeholders represent demonstration assets. |
| Telemetry, alerts, and recommendations | Review simulated observations, alert transitions, and advisory recommendations. | Synthetic readings from the pilot tenant. Operator review precedes action. |
| Device commands and robot tasks | Rehearse interlocked commands and inspect simulated task status and receipts. | Simulated outcomes and tenant-scoped audit records. Physical outputs are disabled. |
| Access and evidence | Review actions and their outcomes with the appropriate tenant role. | Named account activity and persisted audit history within the pilot tenant. |
| Geographic context | View available map context and its attribution. | Public source footprints and coverage vary. Surveyed geometry and satellite terrain are outside the pilot scope. |

Live camera feeds and external Vryndara operation are outside the pilot scope.

The tenant administrator provisions individual accounts and assigns privileges
for the participant's role. Viewers can inspect the demonstration. Operators
receive the permissions required for the agreed exercises. The production API
rejects self-registration. Send onboarding instructions through the approved
private channel, handle password resets through the tenant administrator, and
revoke pilot access when participation ends.

The pilot uses synthetic estate records. Use synthetic names, coordinates,
telemetry, attachments, and operational notes in exercises. The application
stores participant account details, assigned permissions, and audit activity.
Operational logs and audit events can include technical metadata such as request
timing, client IP, and user agent. The geographic view can fetch public map
content from external services. Before inviting participants, add the approved
data region, retention and deletion terms, access contacts, and the active
support and status channels to the participant copy.

Participants sign in through the pilot network, check the Simulation Only
indicator, and follow the simulation walkthrough above. For a problem, report
the UTC time, screen or workflow, visible request ID if available, and a
redacted screenshot via the approved support channel. The pilot operator
records impact and status, assigns an incident owner, and communicates recovery
through the agreed status channel. Use the health, backup, and incident
procedures in this guide for operator response.

### Pilot promotion and ownership

Complete the ownership record before provisioning or inviting pilot users.
Record a named person and backup for each duty. One person can cover multiple
duties when the pilot sponsor approves the assignment.

| Duty | Decision or evidence the owner records |
| --- | --- |
| Pilot sponsor and environment owner | Approved budget, region, private network, availability window, recovery objectives, and cloud account |
| Release operator and approver | Phase 10 gate results, accepted Phase 11 walkthrough, tagged image digests, previous release and rollback result |
| Access and privacy owner | Participant roster, role review cadence, revocation plan, retention terms, and approved participant notice |
| Backup and recovery owner | Scheduled encrypted backup, alert route, restore drill, and measured recovery objectives |
| Incident and support owner | Support contact, status channel, escalation coverage, and incident drill |
| Dependency and security owner | Dependency update cadence, clean CI, vulnerability triage, remediation, and exception approvals |

#### Release sign-off

1. The release operator assembles the candidate image digests, migration
   revision, Phase 10 evidence, and Phase 11 staging results. Include the
   previous deployment's digests, schema compatibility, rollback drill
   result, and agreed post-promotion observation window.
2. The access, backup, incident, and security owners each confirm the
   evidence for their duties. Record each confirmation as a name, UTC time,
   and evidence reference. The release approver checks the combined record
   against the simulation-only launch scope.
3. The approver records **Approved** or **Held**, their name, the UTC
   decision time, approved image digests and scope, and any blockers with
   an owner. An open required gate, a missing owner, or an unresolved
   critical or high finding leaves the release held. A changed image digest
   or launch scope requires updated evidence and a new decision.
4. The release operator promotes the approved digests and checks readiness,
   simulation-only mode, and sign-in before inviting participants. During the
   observation window, record error rate, request latency, resource saturation,
   backup health, and security alerts against the agreed release targets.
   The incident owner coordinates containment if the pilot leaves its
   accepted operating scope. Follow the documented rollback policy and
   record the decision and result. [Migration and rollback policy](#migration-and-rollback-policy).

Copy the following fields into the protected release record. [Staging release evidence record](#staging-release-evidence-record).

| Sign-off field | Record |
| --- | --- |
| Candidate | Image digests, migration revision, pilot environment, and simulation-only scope |
| Owner confirmations | Access, backup, incident, and security owners, with evidence references and UTC timestamps |
| Release decision | Approved or Held, approver, UTC time, and blockers with owners |
| Promotion and recovery | Release operator, observation window, previous digests, schema compatibility, and rollback evidence |
| Release outcome | Production smoke check, observation results, and any incident or rollback reference |

#### Ownership during the pilot

| Responsibility | Owner | Review or action |
| --- | --- | --- |
| Dependency updates | Dependency and security owner | Review updates weekly and on advisories. Record the tested change and CI result before promotion. |
| Encrypted backups and restore | Backup and recovery owner | Review the heartbeat after scheduled backups, investigate missed or stale runs, and record restore drills at the agreed recovery cadence and before changes that affect recoverability. |
| Incident response | Incident and support owner | Respond when an alert or participant report arrives. Own containment, status updates, recovery evidence, and follow-up actions. |
| Access reviews | Access and privacy owner | Check roles before onboarding, review active accounts monthly during the pilot, and revoke access when a participant leaves or changes role. Record reviews and revocations. |
| Vulnerability remediation | Dependency and security owner | Triage scanner findings and advisories, assign remediation owners and target dates, and verify fixes or record approved time-bounded exceptions under the existing vulnerability policy. |

---

## Support & Documentation

- **API Documentation:** http://localhost:8001/docs (Swagger UI)
- **Component Documentation:** See [DEVELOPER_GUIDE.md](guides/DEVELOPER_GUIDE.md)
- **System Architecture:** See [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md)
- **Integration Guide:** See [VRYNDARA_INTEGRATION_GUIDE.md](VRYNDARA_INTEGRATION_GUIDE.md)

---

**Deployment Status:** Private B2B pilot topology selected. Local release
drills have passed. Staging and launch acceptance remain open.
**Last Updated:** November 30, 2026
**Next Phase:** Continue Phase 10 readiness, then complete Phase 11 launch
acceptance. Hardware onboarding remains optional.
