"""Build a source-based, simulation-only Docker Compose customer bundle."""

from __future__ import annotations

import argparse
import hashlib
import re
import stat
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
VERSION_PATTERN = re.compile(
    r"(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)"
    r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
)
INCLUDED_FILES = (
    ".dockerignore",
    "Dockerfile.backend",
    "Dockerfile.backup",
    "LICENSE.txt",
    "docker-compose.yml",
)
INCLUDED_DIRECTORIES = ("ai", "backend", "deploy", "frontend")
INCLUDED_DOCS = ("docs/DEPLOYMENT_GUIDE.md", "docs/INSTALLATION_GUIDE.md")
SCRIPT_MAP = {
    "customer_package/README.md": "README.md",
    "customer_package/install.ps1": "install.ps1",
    "customer_package/install.sh": "install.sh",
    "customer_package/backup.ps1": "backup.ps1",
    "customer_package/backup.sh": "backup.sh",
    "customer_package/backup-common.ps1": "backup-common.ps1",
    "customer_package/start.ps1": "start.ps1",
    "customer_package/start.sh": "start.sh",
    "customer_package/stop.ps1": "stop.ps1",
    "customer_package/stop.sh": "stop.sh",
    "customer_package/update.ps1": "update.ps1",
    "customer_package/update.sh": "update.sh",
    "customer_package/manage-https-trust.ps1": "manage-https-trust.ps1",
    "customer_package/reset-admin-password.ps1": "reset-admin-password.ps1",
    "customer_package/reset-admin-password.py": "reset-admin-password.py",
    "customer_package/backup_crypto.py": "customer_package/backup_crypto.py",
    "customer_package/restore-backup.ps1": "restore-backup.ps1",
    "customer_package/restore-backup.sh": "restore-backup.sh",
}
EXCLUDED_PARTS = {
    ".git",
    ".next",
    ".pytest_cache",
    "__pycache__",
    "backups",
    "build",
    "coverage",
    "customer-data",
    "dist",
    "node_modules",
    "release",
    "venv",
    ".venv",
}
EXCLUDED_SUFFIXES = {
    ".crt",
    ".db",
    ".key",
    ".p12",
    ".pem",
    ".pfx",
    ".pyc",
    ".pyo",
    ".sqlite",
    ".sqlite3",
}


def included(relative_path: Path) -> bool:
    if any(part in EXCLUDED_PARTS for part in relative_path.parts):
        return False
    if any(part.lower().startswith(".env") for part in relative_path.parts):
        return False
    if relative_path.suffix.lower() in EXCLUDED_SUFFIXES:
        return False
    if relative_path.name.lower() in {"initial-admin.txt", "pgpass"}:
        return False
    return True


def package_files(
    launcher_path: Path | None = None, version: str = "1.0.0"
) -> list[tuple[Path, str]]:
    if not VERSION_PATTERN.fullmatch(version):
        raise ValueError(f"Invalid package version: {version}")

    package_root = f"aegis_v{version}"
    entries: list[tuple[Path, str]] = []
    for name in INCLUDED_FILES + INCLUDED_DOCS:
        source = ROOT / Path(name)
        if not source.is_file():
            raise FileNotFoundError(f"Required customer-package file is missing: {name}")
        entries.append((source, f"{package_root}/{name}"))

    for directory in INCLUDED_DIRECTORIES:
        source_dir = ROOT / directory
        if not source_dir.is_dir():
            raise FileNotFoundError(f"Required customer-package directory is missing: {directory}")
        for source in sorted(source_dir.rglob("*")):
            if source.is_file():
                relative = source.relative_to(ROOT)
                if included(relative):
                    entries.append((source, f"{package_root}/{relative.as_posix()}"))

    for source_name, package_name in SCRIPT_MAP.items():
        source = ROOT / Path(source_name)
        if not source.is_file():
            raise FileNotFoundError(f"Required customer installer file is missing: {source_name}")
        entries.append((source, f"{package_root}/{package_name}"))

    launcher = launcher_path or (ROOT / "release" / "Aegis.exe")
    launcher = launcher.resolve()
    if launcher.is_file():
        entries.append((launcher, f"{package_root}/Aegis.exe"))
    launcher_source = ROOT / "customer_package" / "launcher" / "Program.cs"
    if launcher_source.is_file():
        entries.append((launcher_source, f"{package_root}/launcher/Program.cs"))

    return sorted(entries, key=lambda item: item[1])


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--version",
        default="1.0.0",
        help="Package version (for example, 1.0.0 or 1.0.0-rc.1)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="ZIP output path (defaults to release/aegis_v<VERSION>.zip)",
    )
    parser.add_argument(
        "--launcher",
        type=Path,
        help="Windows launcher to include instead of release/Aegis.exe",
    )
    args = parser.parse_args()
    if not VERSION_PATTERN.fullmatch(args.version):
        parser.error(f"invalid package version: {args.version}")
    output = (
        args.output.resolve()
        if args.output
        else ROOT / "release" / f"aegis_v{args.version}.zip"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    entries = package_files(args.launcher, args.version)

    with ZipFile(output, "w", compression=ZIP_DEFLATED, compresslevel=6) as archive:
        for source, archive_name in entries:
            if source.suffix == ".sh":
                info = ZipInfo.from_file(source, archive_name)
                info.external_attr = (stat.S_IFREG | 0o755) << 16
                info.compress_type = ZIP_DEFLATED
                archive.writestr(info, source.read_bytes().replace(b"\r\n", b"\n"))
            elif source.suffix == ".sql":
                archive.writestr(
                    archive_name,
                    source.read_bytes().replace(b"\r\n", b"\n"),
                    compress_type=ZIP_DEFLATED,
                )
            else:
                archive.write(source, archive_name)

    checksum_path = output.with_suffix(output.suffix + ".sha256")
    archive_digest = sha256_file(output)
    checksum_path.write_text(f"{archive_digest}  {output.name}\n", encoding="ascii")
    print(f"Created {output}")
    print(f"ZIP SHA-256: {archive_digest}")
    print(f"Included files: {len(entries)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
