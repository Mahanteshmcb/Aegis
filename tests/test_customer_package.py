import base64
import importlib.util
import io
from pathlib import Path

import pytest

from scripts.build_customer_package import included, package_files


def load_admin_recovery_helper():
    helper = Path(__file__).resolve().parents[1] / "customer_package" / "reset-admin-password.py"
    spec = importlib.util.spec_from_file_location("reset_admin_password_helper", helper)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_customer_package_includes_installers_and_excludes_local_secrets():
    entries = {archive_name for _, archive_name in package_files()}
    repo_root = Path(__file__).resolve().parents[1]

    assert "aegis_v1.0.0/install.ps1" in entries
    assert "aegis_v1.0.0/install.sh" in entries
    assert "aegis_v1.0.0/backup.ps1" in entries
    assert "aegis_v1.0.0/backup.sh" in entries
    assert "aegis_v1.0.0/backup-common.ps1" in entries
    assert "aegis_v1.0.0/customer_package/backup_crypto.py" in entries
    assert "aegis_v1.0.0/restore-backup.ps1" in entries
    assert "aegis_v1.0.0/restore-backup.sh" in entries
    assert "aegis_v1.0.0/Dockerfile.backup" in entries
    assert "aegis_v1.0.0/update.ps1" in entries
    assert "aegis_v1.0.0/update.sh" in entries
    assert "aegis_v1.0.0/manage-https-trust.ps1" in entries
    assert "aegis_v1.0.0/reset-admin-password.ps1" in entries
    assert "aegis_v1.0.0/reset-admin-password.py" in entries
    assert "aegis_v1.0.0/deploy/customer/roles.sql" in entries
    assert "aegis_v1.0.0/launcher/Program.cs" in entries
    if (repo_root / "release" / "Aegis.exe").is_file():
        assert "aegis_v1.0.0/Aegis.exe" in entries
    assert not any(Path(name).name.startswith(".env") for name in entries)
    assert not any(name.endswith(("initial-admin.txt", "pgpass")) for name in entries)
    assert all(name.startswith("aegis_v1.0.0/") for name in entries)


def test_customer_package_uses_validated_version_for_archive_root():
    entries = {archive_name for _, archive_name in package_files(version="2.3.4-rc.1")}

    assert "aegis_v2.3.4-rc.1/install.ps1" in entries
    assert all(name.startswith("aegis_v2.3.4-rc.1/") for name in entries)
    with pytest.raises(ValueError, match="Invalid package version"):
        package_files(version="../unsafe")


def test_customer_package_filter_rejects_credentials_and_local_state():
    excluded_paths = (
        Path(".env.production"),
        Path("backend/.env"),
        Path("customer-data/initial-admin.txt"),
        Path("backend/database.key"),
        Path("backend/local.db"),
    )

    assert all(not included(path) for path in excluded_paths)


def test_https_trust_script_is_fingerprint_verified_and_user_scoped():
    script = Path(__file__).resolve().parents[1] / "customer_package" / "manage-https-trust.ps1"
    source = script.read_text(encoding="utf-8")

    assert "StoreLocation]::CurrentUser" in source
    assert "StoreName]::Root" in source
    assert "ExpectedSha256" in source
    assert "string]::Equals($Fingerprint, $ExpectedSha256" in source
    assert "X509KeyUsageFlags]::KeyCertSign" in source
    assert "Store.Remove($Match)" in source


def test_admin_recovery_only_updates_an_admin_with_the_development_default():
    helper = Path(__file__).resolve().parents[1] / "customer_package" / "reset-admin-password.py"
    source = helper.read_text(encoding="utf-8")

    assert "WHERE role IN ('admin', 'superadmin')" in source
    assert 'bcrypt.checkpw(\n            b"admin1234"' in source
    assert "WHERE id = :user_id AND hashed_password = :old_hash" in source
    assert "getpass(" in source


def test_admin_recovery_rejects_sqlite_url_overrides():
    helper = Path(__file__).resolve().parents[1] / "customer_package" / "reset-admin-password.py"
    source = helper.read_text(encoding="utf-8")

    assert 'get_backend_name() != "postgresql"' in source
    assert "host-shell DATABASE_URL" in source


def test_admin_recovery_clears_host_database_url_before_compose():
    script = Path(__file__).resolve().parents[1] / "customer_package" / "reset-admin-password.ps1"
    source = script.read_text(encoding="utf-8")

    assert "Remove-Item Env:DATABASE_URL" in source
    assert "$env:DATABASE_URL = $PreviousDatabaseUrl" in source


def test_launcher_admin_recovery_payload_is_decoded_and_validated():
    helper = load_admin_recovery_helper()
    password = "cedar-river-lantern-maple"
    request = base64.b64encode(f"admin@example.com\n{password}\n{password}".encode("utf-8"))

    assert helper.decode_launcher_request(request) == ("admin@example.com", password, password)
    helper.validate_password(password, password)
    with pytest.raises(ValueError, match="at least 16 characters"):
        helper.validate_password("too-short", "too-short")
    with pytest.raises(ValueError, match="72 UTF-8 bytes"):
        helper.validate_password("é" * 37, "é" * 37)
    with pytest.raises(ValueError, match="did not match"):
        helper.validate_password(password, password + "different")
    with pytest.raises(ValueError, match="invalid input"):
        helper.decode_launcher_request(base64.b64encode(b"admin@example.com\nonly-two-fields"))


def test_launcher_admin_recovery_rejects_trailing_stdin_data(monkeypatch):
    helper = load_admin_recovery_helper()
    request = base64.b64encode(b"admin@example.com\ncedar-river-lantern-maple\ncedar-river-lantern-maple")

    class RedirectedInput:
        buffer = io.BytesIO(request + b"\nextra")

    monkeypatch.setattr(helper.sys, "stdin", RedirectedInput())
    with pytest.raises(ValueError, match="invalid input"):
        helper.read_launcher_request()


def test_windows_launcher_guides_admin_recovery_and_passphrases():
    root = Path(__file__).resolve().parents[1] / "customer_package"
    launcher = (root / "launcher" / "Program.cs").read_text(encoding="utf-8")
    script = (root / "reset-admin-password.ps1").read_text(encoding="utf-8")
    helper = (root / "reset-admin-password.py").read_text(encoding="utf-8")

    assert "RecoverAdminPassword" in launcher
    assert "Convert.ToBase64String" in launcher
    assert "four unrelated words" in launcher.lower()
    assert "$FromLauncher" in script
    assert "--stdin-base64" in script
    assert "decode_launcher_request" in helper


def test_customer_backup_scripts_encrypt_and_bound_retention():
    root = Path(__file__).resolve().parents[1] / "customer_package"
    powershell = (root / "backup.ps1").read_text(encoding="utf-8")
    shell = (root / "backup.sh").read_text(encoding="utf-8")
    launcher = (root / "launcher" / "Program.cs").read_text(encoding="utf-8")

    assert "three-backup retention limit" in (root / "backup-common.ps1").read_text(encoding="utf-8")
    assert "Convert-AegisLegacyBackups" in (root / "backup-common.ps1").read_text(encoding="utf-8")
    assert "AES-256-GCM" in (root / "backup-common.ps1").read_text(encoding="utf-8")
    assert "New-AegisEncryptedBackup" in powershell
    assert "encrypt" in shell
    assert "RestoreBackup" in launcher
    assert "RedirectStandardInput = standardInput != null" in launcher
