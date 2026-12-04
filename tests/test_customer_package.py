from pathlib import Path

from scripts.build_customer_package import included, package_files


def test_customer_package_includes_installers_and_excludes_local_secrets():
    entries = {archive_name for _, archive_name in package_files()}
    repo_root = Path(__file__).resolve().parents[1]

    assert "Aegis-Simulation-Compose/install.ps1" in entries
    assert "Aegis-Simulation-Compose/install.sh" in entries
    assert "Aegis-Simulation-Compose/deploy/customer/roles.sql" in entries
    assert "Aegis-Simulation-Compose/launcher/Program.cs" in entries
    if (repo_root / "release" / "Aegis.exe").is_file():
        assert "Aegis-Simulation-Compose/Aegis.exe" in entries
    assert not any(Path(name).name.startswith(".env") for name in entries)
    assert not any(name.endswith(("initial-admin.txt", "pgpass")) for name in entries)


def test_customer_package_filter_rejects_credentials_and_local_state():
    excluded_paths = (
        Path(".env.production"),
        Path("backend/.env"),
        Path("customer-data/initial-admin.txt"),
        Path("backend/database.key"),
        Path("backend/local.db"),
    )

    assert all(not included(path) for path in excluded_paths)
