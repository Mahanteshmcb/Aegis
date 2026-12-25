# Aegis simulation-only Compose package

**Release:** See the version in the ZIP filename and extracted folder name.

The versioned ZIP and its extracted directory use matching names, such as
`aegis_v1.0.0.zip` and `aegis_v1.0.0/`.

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
system folder. The ZIP is not password-protected. On first install, the
installer generates a one-time administrator password; change it after signing
in. Then run one of:

On Windows, double-click `Aegis.exe` if the package includes it. The manager
shows setup progress and Docker build output, then provides controls to start,
stop, back up, restore, recover an administrator password, and update Aegis or
open the releases page. Its progress shows setup stages; Docker output
identifies image build steps, not individual Windows files. Docker Desktop is
still required.

The Windows manager is unsigned. Windows may show a security warning; only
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
is discarded after certificate creation. HTTPS is enabled immediately, but
the browser will show a trust warning until you explicitly trust the local CA.
The installer never changes certificate trust automatically.

On Windows, click **Trust this device** in `Aegis.exe`, review the displayed
SHA-256 fingerprint, and confirm. This trusts only this installation's CA in
the current Windows user's root store; it does not require administrator
rights. Restart Edge afterward. **Remove HTTPS trust** removes that exact CA
from the same user store. Without the GUI, run
`.\manage-https-trust.ps1 -Action Trust` or `-Action Remove`; the script shows
the fingerprint and requires you to type it to confirm.

On macOS, verify the CA fingerprint first, then add it to only your login
keychain:

```sh
openssl x509 -in customer-data/tls/ca.crt -noout -fingerprint -sha256
security add-trusted-cert -r trustRoot \
  -k "$HOME/Library/Keychains/login.keychain-db" customer-data/tls/ca.crt
```

To remove it, open **Keychain Access**, select the `login` keychain, locate
`Aegis-Local-Localhost-CA`, verify its fingerprint, and delete that certificate.

On Debian or Ubuntu, trusting through the OS store affects all accounts on the
machine and requires administrator approval:

```sh
openssl x509 -in customer-data/tls/ca.crt -noout -fingerprint -sha256
sudo install -m 0644 customer-data/tls/ca.crt \
  /usr/local/share/ca-certificates/aegis-local-ca.crt
sudo update-ca-certificates
```

Remove the same file and run `sudo update-ca-certificates` to revoke that local
trust. On Fedora or RHEL, use
`/etc/pki/ca-trust/source/anchors/aegis-local-ca.crt` and run
`sudo update-ca-trust extract`; remove the file and run the command again to
remove trust. Firefox may use its own certificate store; if it still warns,
import the verified `ca.crt` under **Settings > Privacy & Security >
Certificates > View Certificates > Authorities**, enable trust for
identifying websites, and remove it from the same list when no longer needed.

Each installation has a different local CA. Do not copy a CA certificate
between installations or devices, and never distribute a CA private key. This
localhost CA is only for `aegis.localhost`; it is not a certificate for a
public website. The server private key and credential file are restricted to
the installing user.

Open <https://aegis.localhost>. The site is loopback-only. Save the initial
administrator credentials securely, sign in, and delete
`customer-data/initial-admin.txt` after changing the password.

## Operate

Use `start.ps1` / `start.sh` to start the existing installation and
`stop.ps1` / `stop.sh` to stop it. Stopping does not delete database volumes.
Keep the whole extracted directory together; Compose configuration and local
data paths are relative to it.

Create an on-device encrypted full-database backup with **Back up data** in the
Windows manager, `.\backup.ps1 -BackupName before-update`, or
`./backup.sh before-update`. Choose a descriptive name and enter a separate
backup password twice. Use at least 16 characters; four unrelated words joined
with hyphens can be easier to remember. Backups use AES-256-GCM with a
password-derived key; the password is never saved. Keep it separately—Aegis
cannot recover a forgotten backup password. Each backup contains all tenants,
accounts, and password hashes. The newest three encrypted backups are retained;
older encrypted backups are removed after a new backup succeeds.

Use **Restore backup** in the Windows manager to select a `.aegisbackup` file.
Restoring replaces the full current database, first creates a safety backup,
and requires the backup password. The current database is automatically rolled
back if restoration fails. Linux and macOS users can run
`./restore-backup.sh customer-data/backups/<backup-file>.aegisbackup`.

Backups created by older releases use the unencrypted `.dump` format. During
the next backup, Aegis encrypts recognized legacy dump files with that backup
password and removes their plaintext copies only after encryption succeeds.
Unrecognized or failed conversions are reported and left untouched; they are
not shown by **Restore backup**.

To update, download the chosen release, close the Aegis manager, and extract
the ZIP over the existing package folder. Preserve `.env.customer` and the
entire `customer-data` directory. Reopen `Aegis.exe` and choose **Install /
Update**; this creates an encrypted database backup before applying migrations.
On Linux
or macOS, run `./update.sh`; on Windows PowerShell without the GUI, run
`.\update.ps1`. Updates preserve customer files and database storage, but do
not run an older application version against a newer database schema.
Restoring a database backup may be necessary to roll back.

The manager's **Get another version** button opens GitHub Releases. Choose a
release there before extracting it over the existing folder.

### Recovering from the development-default administrator password

If startup reports `A development default administrator password is present`,
do not delete the package folder or database volume. Extract the latest package
over the existing folder, preserving `.env.customer` and `customer-data`.
On Windows, choose **Recover admin** in `Aegis.exe`, enter the exact email used
to sign in, and set a new password. Use at least 16 characters; four unrelated
words can be easier to remember. The manager updates only an administrator
whose current hash matches `admin1234`, and never writes the new password to a
file or command line. After success, choose **Install / Update** to create an
encrypted pre-update backup and restart Aegis. The backup password is separate
from the administrator password; save it separately.

Without the launcher, use an interactive PowerShell window opened in the
package folder and run:

```powershell
.\reset-admin-password.ps1
```

The utility lists administrator emails, asks which account to recover, and
prompts twice for a new password without displaying it. It updates only that
account, only when its current hash matches `admin1234`; it does not reset the
database or other account data. After it reports success, choose **Install /
Update** in `Aegis.exe` to rebuild and restart the backend; this makes a
separate pre-update backup. If the account does not match the development
default, the utility refuses to change it.

If password recovery reports `unable to open database file`, an activated
Python/Conda shell may have a `DATABASE_URL` variable pointing to a local
SQLite file. PowerShell recovery scripts temporarily ignore that host variable
so Compose uses the PostgreSQL URL from `.env.customer`. Until the updated
package is extracted, run `Remove-Item Env:DATABASE_URL` in the same
PowerShell window and retry `.\reset-admin-password.ps1`.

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
or a self-contained `.exe`/`.msi` application. The optional `Aegis.exe` is a
Windows GUI manager for the included PowerShell scripts and still requires
Docker Desktop.
Verify the ZIP's `.sha256` sidecar before distribution.
