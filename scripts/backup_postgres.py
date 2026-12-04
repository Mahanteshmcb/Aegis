"""Stream a PostgreSQL logical backup into an authenticated encrypted archive."""

import argparse
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import re
import subprocess
import tempfile
from uuid import uuid4


ARCHIVE_NAME = re.compile(r"aegis-postgres-([0-9]{8}T[0-9]{6}Z)-[0-9a-f]{32}\.cms")
ARCHIVE_TIME_FORMAT = "%Y%m%dT%H%M%SZ"


def _prune_expired_archives(destination: Path, keep: Path, cutoff: datetime) -> None:
    for entry in destination.iterdir():
        match = ARCHIVE_NAME.fullmatch(entry.name)
        if entry == keep or not match or entry.is_symlink() or not entry.is_file():
            continue
        try:
            created = datetime.strptime(match[1], ARCHIVE_TIME_FORMAT).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if created < cutoff:
            entry.unlink(missing_ok=True)


def create_backup(
    destination: Path, recipient: Path, timeout: int, *, retention_days: int | None = None
) -> Path:
    if not os.environ.get("PGSERVICE"):
        raise ValueError("Set PGSERVICE to the protected PostgreSQL backup service alias.")
    if timeout <= 0:
        raise ValueError("The backup timeout must be positive.")
    if retention_days is not None and retention_days <= 0:
        raise ValueError("The backup retention period must be positive.")

    timestamp = datetime.now(timezone.utc).strftime(ARCHIVE_TIME_FORMAT)
    archive = destination / f"aegis-postgres-{timestamp}-{uuid4().hex}.cms"
    with tempfile.NamedTemporaryFile(dir=destination, suffix=".partial", delete=False) as encrypted:
        partial = Path(encrypted.name)
        try:
            _encrypt_dump(recipient, encrypted, timeout)
            encrypted.flush()
            os.fsync(encrypted.fileno())
            encrypted.close()
            os.replace(partial, archive)
            heartbeat = Path(
                os.environ.get(
                    "AEGIS_BACKUP_HEARTBEAT_PATH",
                    str(destination / ".aegis-backup-last-success"),
                )
            )
            heartbeat.parent.mkdir(parents=True, exist_ok=True)
            temporary_heartbeat = heartbeat.with_name(
                f"{heartbeat.name}.{uuid4().hex}.tmp"
            )
            completed_at = datetime.now(timezone.utc)
            try:
                temporary_heartbeat.write_text(completed_at.isoformat(), encoding="utf-8")
                # The API runs under a different user and reads only this timestamp.
                temporary_heartbeat.chmod(0o644)
                os.replace(temporary_heartbeat, heartbeat)
            finally:
                temporary_heartbeat.unlink(missing_ok=True)
        finally:
            encrypted.close()
            partial.unlink(missing_ok=True)

    if retention_days is not None:
        _prune_expired_archives(destination, archive, completed_at - timedelta(days=retention_days))
    return archive


def _encrypt_dump(recipient: Path, encrypted, timeout: int) -> None:
    with subprocess.Popen(
        ["pg_dump", "--no-password", "--format=custom", "--no-owner", "--no-acl"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as dump:
        try:
            subprocess.run(
                [
                    "openssl", "cms", "-encrypt", "-aes-256-gcm", "-binary",
                    "-stream", "-outform", "DER", str(recipient.resolve()),
                ],
                stdin=dump.stdout,
                stdout=encrypted,
                stderr=subprocess.DEVNULL,
                check=True,
                timeout=timeout,
            )
            dump.stdout.close()
            if dump.wait(timeout=timeout) != 0:
                raise RuntimeError("pg_dump failed.")
        finally:
            if dump.poll() is None:
                dump.kill()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="Existing protected backup directory")
    parser.add_argument("recipient", type=Path, help="Backup recipient's public certificate")
    parser.add_argument("--timeout", type=int, default=3600, help="Maximum encryption time in seconds")
    parser.add_argument("--retention-days", type=int, help="Prune expired Aegis archives after a successful backup")
    args = parser.parse_args()
    try:
        archive = create_backup(args.destination, args.recipient, args.timeout, retention_days=args.retention_days)
    except subprocess.CalledProcessError:
        parser.exit(1, "Backup failed while encrypting the database dump.\n")
    except subprocess.TimeoutExpired:
        parser.exit(1, "Backup timed out.\n")
    except OSError as exc:
        parser.exit(1, f"Could not write or run the backup ({type(exc).__name__}).\n")
    except (RuntimeError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    print(archive)


if __name__ == "__main__":
    main()
