# Aegis simulation-only Compose package

**Release:** V1 workstation bundle (1.0.0).

This package installs the workstation edition of Aegis. It is not a public
cloud deployment or a claim of hardware commissioning.

## Requirements

- Docker Engine with Docker Compose v2 (`docker compose`).
- Internet access for the first image build and dependency download.
- OpenSSL on Linux and macOS (Windows uses a temporary container for it).
- A writable directory owned by the installing user.
- Ports 80 and 443 available on the local machine.

Windows users need Docker Desktop with its WSL2 backend. Linux users need Docker
Engine and the Compose plugin. macOS users need Docker Desktop. The package
builds the application from its included source, so first startup can take
several minutes.

## Install

Extract the ZIP to a user-owned directory. Do not extract it into a shared
system folder. Then run one of:

On Windows, double-click `Aegis.exe` if the package includes it. It installs
on first launch and starts the existing installation on later launches. The
launcher opens the local dashboard after startup. It is a convenience launcher,
not a self-contained application: Docker Desktop is still required. To stop
Aegis, run `.\Aegis.exe --stop` from PowerShell in the extracted folder.

The Windows launcher is unsigned. Windows may show a security warning; only
run it if you trust the source of the package.

Without the launcher, or on first-run troubleshooting, run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1
```

```sh
./install.sh
```

The installer creates unique local database/signing secrets, a local
certificate authority and a certificate for `aegis.localhost`, and a one-time
administrator credential file in `customer-data`. The authority's private key
is discarded after certificate creation. Review `customer-data/tls/ca.crt`
before manually trusting it in the current user's/browser trust store; the
installer does not modify system trust. The server private key and credential
file are restricted to the installing user.

Open <https://aegis.localhost>. The site is loopback-only. Save the initial
administrator credentials securely, sign in, and delete
`customer-data/initial-admin.txt` after changing the password.

## Operate

Use `start.ps1` / `start.sh` to start the existing installation and
`stop.ps1` / `stop.sh` to stop it. Stopping does not delete database volumes.
Keep the whole extracted directory together; Compose configuration and local
data paths are relative to it.

## Verify the installation

In PowerShell, from the extracted package folder, check service state:

```powershell
docker compose --project-name aegis-customer --env-file .env.customer -f docker-compose.yml -f deploy/compose.local.yml -f deploy/compose.customer.yml ps
```

PostgreSQL and the backend should report healthy, while the frontend and edge
should be running. The migration service should have exited successfully.
Check the backend readiness endpoint and frontend login page:

```powershell
curl.exe --fail --insecure https://aegis.localhost/api/v1/health/ready
curl.exe --fail --insecure --silent --show-error --output NUL --write-out "%{http_code}" https://aegis.localhost/login
```

For these local-only diagnostics, `--insecure` bypasses browser trust checking;
it does not install or trust the local certificate. Verify application-to-
database access using the backend's runtime database account:

```powershell
docker compose --project-name aegis-customer --env-file .env.customer -f docker-compose.yml -f deploy/compose.local.yml -f deploy/compose.customer.yml exec -T backend python -c "import os; from sqlalchemy import create_engine, text; connection = create_engine(os.environ['DATABASE_URL']).connect(); print(connection.execute(text('SELECT current_database(), current_user')).one()); connection.close()"
```

The expected database row is `('aegis_db', 'aegis_app')`. Sign in through the
browser using `customer-data/initial-admin.txt`, change the one-time password,
then delete that credential file. Do not delete the Compose database volume
when stopping the app.

The installation binds only to loopback, uses local PostgreSQL storage, and
keeps physical outputs and media uploads disabled. Do not expose it to a
network or use it for production operations. There is no shared monitoring,
managed secret service, scheduled off-device backup, licensed site imagery, or
screen-reader/touch-device acceptance in this package. Follow the deployment
guide and complete the deferred customer-launch gates before any wider rollout.

This ZIP is a source-based installation bundle, not a signed native installer
or a self-contained `.exe`/`.msi` application. The optional `Aegis.exe` only
launches the included PowerShell scripts and still requires Docker Desktop.
Verify the ZIP's `.sha256` sidecar before distribution.
