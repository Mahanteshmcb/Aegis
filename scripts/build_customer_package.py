"""Build a source-based, simulation-only Docker Compose customer bundle."""

from __future__ import annotations

import argparse
import hashlib
import stat
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOT = "Aegis-Simulation-Compose"
INCLUDED_FILES = (
    ".dockerignore",
    "Dockerfile.backend",
    "LICENSE.txt",
    "docker-compose.yml",
)
INCLUDED_DIRECTORIES = ("ai", "backend", "deploy", "frontend")
INCLUDED_DOCS = ("docs/DEPLOYMENT_GUIDE.md", "docs/INSTALLATION_GUIDE.md")
SCRIPT_MAP = {
    "customer_package/README.md": "README.md",
    "customer_package/install.ps1": "install.ps1",
    "customer_package/install.sh": "install.sh",
    "customer_package/start.ps1": "start.ps1",
    "customer_package/start.sh": "start.sh",
    "customer_package/stop.ps1": "stop.ps1",
    "customer_package/stop.sh": "stop.sh",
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


def package_files() -> list[tuple[Path, str]]:
    entries: list[tuple[Path, str]] = []
    for name in INCLUDED_FILES + INCLUDED_DOCS:
        source = ROOT / Path(name)
        if not source.is_file():
            raise FileNotFoundError(f"Required customer-package file is missing: {name}")
        entries.append((source, f"{PACKAGE_ROOT}/{name}"))

    for directory in INCLUDED_DIRECTORIES:
        source_dir = ROOT / directory
        if not source_dir.is_dir():
            raise FileNotFoundError(f"Required customer-package directory is missing: {directory}")
        for source in sorted(source_dir.rglob("*")):
            if source.is_file():
                relative = source.relative_to(ROOT)
                if included(relative):
                    entries.append((source, f"{PACKAGE_ROOT}/{relative.as_posix()}"))

    for source_name, package_name in SCRIPT_MAP.items():
        source = ROOT / Path(source_name)
        if not source.is_file():
            raise FileNotFoundError(f"Required customer installer file is missing: {source_name}")
        entries.append((source, f"{PACKAGE_ROOT}/{package_name}"))

    launcher = ROOT / "release" / "Aegis.exe"
    if launcher.is_file():
        entries.append((launcher, f"{PACKAGE_ROOT}/Aegis.exe"))
    launcher_source = ROOT / "customer_package" / "launcher" / "Program.cs"
    if launcher_source.is_file():
        entries.append((launcher_source, f"{PACKAGE_ROOT}/launcher/Program.cs"))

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
        "--output",
        type=Path,
        default=ROOT / "release" / "aegis-simulation-compose.zip",
        help="ZIP output path",
    )
    args = parser.parse_args()
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    entries = package_files()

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
