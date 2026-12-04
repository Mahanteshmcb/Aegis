"""Release drills against disposable databases on an isolated PostgreSQL server."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
import json
import os
import secrets
import subprocess
import sys
from uuid import uuid4

import psycopg2
import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from backend import database
from backend.routers.digital_twin_history import list_device_history
from backend.services.digital_twin import tick_once
from backend.services import domain_simulation
from scripts.backup_postgres import create_backup
from scripts.verify_postgres_role import verify_role


POSTGRES_ADMIN_URL = os.environ.get("AEGIS_TEST_POSTGRES_ADMIN_URL")
pytestmark = pytest.mark.skipif(
    not POSTGRES_ADMIN_URL,
    reason="Set AEGIS_TEST_POSTGRES_ADMIN_URL for disposable PostgreSQL release drills",
)


@pytest.fixture
def postgres_release(monkeypatch):
    admin_url = make_url(POSTGRES_ADMIN_URL)
    assert admin_url.get_backend_name() == "postgresql"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    prefix = f"aegis_drill_{uuid4().hex[:12]}"
    migrator, runtime, backup = (f"{prefix}_{role}" for role in ("migrator", "runtime", "backup"))
    migrator_password, runtime_password = secrets.token_hex(24), secrets.token_hex(24)
    backup_password = secrets.token_hex(24)
    databases = []
    roles = []

    def create_database(suffix):
        name = f"{prefix}_{suffix}"
        with admin.connect() as conn:
            conn.exec_driver_sql(f"CREATE DATABASE {name} OWNER {migrator}")
            databases.append(name)
            conn.exec_driver_sql(f"REVOKE CONNECT, TEMPORARY ON DATABASE {name} FROM PUBLIC")
            conn.exec_driver_sql(f"GRANT CONNECT ON DATABASE {name} TO {runtime}, {backup}")
        owner_url = admin_url.set(database=name, username=migrator, password=migrator_password)
        app_url = admin_url.set(database=name, username=runtime, password=runtime_password)
        backup_url = admin_url.set(database=name, username=backup, password=backup_password)
        setup = create_engine(admin_url.set(database=name))
        try:
            with setup.begin() as conn:
                conn.exec_driver_sql("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
                conn.exec_driver_sql(f"GRANT USAGE, CREATE ON SCHEMA public TO {migrator}")
                conn.exec_driver_sql(f"GRANT USAGE ON SCHEMA public TO {runtime}, {backup}")
        finally:
            setup.dispose()
        owner = create_engine(owner_url)
        try:
            with owner.begin() as conn:
                conn.exec_driver_sql(
                    "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
                    f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {runtime}"
                )
                conn.exec_driver_sql(
                    "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
                    f"GRANT USAGE, SELECT ON SEQUENCES TO {runtime}"
                )
                for object_type in ("TABLES", "SEQUENCES"):
                    conn.exec_driver_sql(
                        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
                        f"GRANT SELECT ON {object_type} TO {backup}"
                    )
        finally:
            owner.dispose()
        return owner_url, app_url, backup_url

    try:
        with admin.connect() as conn:
            for role, password in (
                (migrator, migrator_password), (runtime, runtime_password), (backup, backup_password)
            ):
                conn.exec_driver_sql(
                    f"CREATE ROLE {role} LOGIN PASSWORD '{password}' "
                    "NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"
                )
                roles.append(role)
        monkeypatch.setattr(database.settings, "environment", "prod")
        monkeypatch.setattr(database.settings, "bootstrap_admin_email", "release-drill@example.com")
        monkeypatch.setattr(
            database.settings, "bootstrap_admin_password", SecretStr(secrets.token_hex(24))
        )
        yield create_database
    finally:
        with admin.connect() as conn:
            for name in reversed(databases):
                conn.exec_driver_sql(f"DROP DATABASE {name} WITH (FORCE)")
            for role in reversed(roles):
                conn.exec_driver_sql(f"DROP ROLE {role}")
        admin.dispose()


def _upgrade(monkeypatch, owner_url, revision="head"):
    monkeypatch.setenv("MIGRATION_DATABASE_URL", owner_url.render_as_string(hide_password=False))
    command.upgrade(Config("backend/alembic.ini"), revision)


def _init_app(monkeypatch, app_url):
    engine = create_engine(app_url, hide_parameters=True)
    try:
        monkeypatch.setattr(database.settings, "database_url", app_url.render_as_string(hide_password=False))
        monkeypatch.setattr(database, "engine", engine)
        monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=engine))
        database.init_db()
        with database.SessionLocal() as db:
            snapshots = tick_once(db)
            car = next(asset for asset in snapshots if asset["device_id"] == "estate-covered-car-1")
            assert car["state"]["activity"] == "parked"
            assert any(asset["kind"] == "sensor" and "sampled_at" in asset["state"] for asset in snapshots)
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT version_num FROM alembic_version")) == "0034_scene_templates"
            assert conn.scalar(text("SELECT has_schema_privilege('public', 'CREATE')")) is False
            user = conn.execute(text("SELECT email, role FROM users")).one()
            assert user == ("release-drill@example.com", "admin")
            device_count = conn.scalar(text("SELECT count(*) FROM digital_twin_devices"))
            assert device_count > 0
            return user, device_count
    finally:
        engine.dispose()


def _postgres_tool(tool, url, *args):
    env = {**os.environ, "PGPASSWORD": url.password, "PGCONNECT_TIMEOUT": "5"}
    subprocess.run(
        [
            tool, "--no-password", "--host", url.host, "--port", str(url.port or 5432),
            "--username", url.username, "--dbname", url.database, *args,
        ],
        env=env,
        check=True,
        timeout=120,
    )


def test_fresh_postgres_migration_and_encrypted_restore(monkeypatch, postgres_release, tmp_path):
    source_owner, source_app, source_backup = postgres_release("source")
    _upgrade(monkeypatch, source_owner)
    expected = _init_app(monkeypatch, source_app)
    backup_engine = create_engine(source_backup, hide_parameters=True)
    try:
        with backup_engine.connect() as conn:
            assert conn.scalar(text("SELECT has_table_privilege('tenants', 'INSERT')")) is False
            assert conn.scalar(text("SELECT has_schema_privilege('public', 'CREATE')")) is False
    finally:
        backup_engine.dispose()

    service_file = tmp_path / "pg_service.conf"
    service_file.write_text(
        "[drill]\n"
        f"host={source_backup.host}\nport={source_backup.port or 5432}\n"
        f"user={source_backup.username}\ndbname={source_backup.database}\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PGSERVICEFILE", str(service_file))
    monkeypatch.setenv("PGSERVICE", "drill")
    monkeypatch.setenv("PGPASSWORD", source_backup.password)

    cert = tmp_path / "drill.pem"
    key = tmp_path / "drill.key"
    subprocess.run(
        [
            "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
            "-subj", "/CN=Aegis disposable backup drill", "-keyout", str(key), "-out", str(cert),
        ],
        check=True,
        capture_output=True,
        timeout=30,
    )
    destination = tmp_path / "encrypted"
    destination.mkdir()
    encrypted = create_backup(destination, cert, timeout=30)
    heartbeat = destination / ".aegis-backup-last-success"
    assert set(destination.iterdir()) == {encrypted, heartbeat}
    assert heartbeat.read_text(encoding="utf-8").strip()
    if os.name != "nt":
        assert (heartbeat.stat().st_mode & 0o777) == 0o644
        assert (encrypted.stat().st_mode & 0o777) == 0o600
    encrypted_bytes = encrypted.read_bytes()
    assert encrypted_bytes and not encrypted_bytes.startswith(b"PGDMP")
    expired = destination / f"aegis-postgres-20000101T000000Z-{'0' * 32}.cms"
    expired.write_bytes(encrypted_bytes)
    unrelated = destination / "manual-archive.cms"
    unrelated.write_bytes(b"keep")

    decrypt = [
        "openssl", "cms", "-decrypt", "-binary", "-inform", "DER",
        "-recip", str(cert), "-inkey", str(key),
    ]
    corrupt = bytearray(encrypted_bytes)
    corrupt[len(corrupt) // 2] ^= 1
    assert subprocess.run(decrypt, input=corrupt, capture_output=True, timeout=30).returncode != 0

    monkeypatch.setenv("PGSERVICE", "nonexistent-drill-service")
    with pytest.raises((RuntimeError, subprocess.CalledProcessError)):
        create_backup(destination, cert, timeout=30, retention_days=30)
    assert set(destination.iterdir()) == {encrypted, heartbeat, expired, unrelated}
    monkeypatch.setenv("PGSERVICE", "drill")
    retained = create_backup(destination, cert, timeout=30, retention_days=30)
    assert set(destination.iterdir()) == {encrypted, heartbeat, retained, unrelated}
    assert unrelated.read_bytes() == b"keep"
    monkeypatch.delenv("PGSERVICE")

    archive = tmp_path / "simulation-drill.dump"
    with archive.open("xb") as plaintext:
        subprocess.run(
            [*decrypt, "-in", str(retained)], stdout=plaintext,
            stderr=subprocess.PIPE, check=True, timeout=30,
        )
    restore_owner, restore_app, _ = postgres_release("restore")
    _postgres_tool(
        "pg_restore", restore_owner, "--single-transaction", "--no-owner", "--no-acl", str(archive)
    )
    monkeypatch.setattr(database.settings, "bootstrap_admin_email", None)
    monkeypatch.setattr(database.settings, "bootstrap_admin_password", None)
    assert _init_app(monkeypatch, restore_app) == expected


def test_postgres_upgrades_from_revision_0020(monkeypatch, postgres_release):
    owner, app, _ = postgres_release("legacy")
    _upgrade(monkeypatch, owner, "0020_device_scene_models")
    owner_engine = create_engine(owner)
    try:
        with owner_engine.begin() as conn:
            # Emulate a legacy installation whose Alembic table was never widened.
            conn.exec_driver_sql(
                "ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR(32)"
            )
    finally:
        owner_engine.dispose()
    _upgrade(monkeypatch, owner)
    _init_app(monkeypatch, app)


def test_postgres_role_verifier_checks_effective_release_permissions(monkeypatch, postgres_release, tmp_path):
    owner, app, backup = postgres_release("grants")
    _upgrade(monkeypatch, owner)

    def report(url, profile):
        with closing(psycopg2.connect(**url.translate_connect_args(username="user"))) as connection:
            return verify_role(connection, profile)

    for url, profile in ((owner, "migrator"), (app, "runtime"), (backup, "backup")):
        result = report(url, profile)
        assert result["passed"], result["checks"]

    owner_engine = create_engine(owner)
    try:
        with owner_engine.begin() as connection:
            connection.exec_driver_sql(f"GRANT CREATE ON SCHEMA public TO {app.username}")
            connection.exec_driver_sql(f"REVOKE INSERT ON public.tenants FROM {app.username}")
            connection.exec_driver_sql(f"GRANT UPDATE (name) ON public.tenants TO {backup.username}")
        runtime = report(app, "runtime")
        assert not runtime["passed"]
        assert not runtime["checks"]["no_database_ddl"]
        assert not runtime["checks"]["required_application_grants"]
        assert not report(backup, "backup")["checks"]["no_excess_application_grants"]
    finally:
        owner_engine.dispose()

    service_file = tmp_path / "pg_service.conf"
    service_file.write_text(
        f"[drill]\nhost={app.host}\nport={app.port or 5432}\nuser={app.username}\ndbname={app.database}\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [sys.executable, "scripts/verify_postgres_role.py", "runtime"],
        env={**os.environ, "PGSERVICEFILE": str(service_file), "PGSERVICE": "drill", "PGPASSWORD": app.password},
        capture_output=True, text=True, timeout=20,
    )
    assert result.returncode == 1
    assert json.loads(result.stdout) == runtime


def test_production_bootstrap_retries_atomically_and_preserves_edits(monkeypatch, postgres_release):
    owner, app, _ = postgres_release("bootstrap")
    _upgrade(monkeypatch, owner)
    engine = create_engine(app, hide_parameters=True)
    monkeypatch.setattr(database, "engine", engine)

    def seed_then_fail(db, tenant_id):
        seed_resources(db, tenant_id)
        raise RuntimeError("simulated seed interruption")

    seed_resources = domain_simulation.seed_demo_resource_data
    try:
        with monkeypatch.context() as fixture:
            fixture.setattr(domain_simulation, "seed_demo_resource_data", seed_then_fail)
            with pytest.raises(RuntimeError, match="simulated seed interruption"):
                database.init_db()
        with engine.connect() as conn:
            for table in ("tenants", "users", "zones", "digital_twin_devices", "storage_facilities"):
                assert conn.scalar(text(f"SELECT count(*) FROM {table}")) == 0

        with ThreadPoolExecutor(max_workers=2) as executor:
            retries = [executor.submit(database.init_db) for _ in range(2)]
            for retry in retries:
                retry.result(timeout=30)

        with engine.begin() as conn:
            assert conn.scalar(text("SELECT count(*) FROM tenants")) == 1
            assert conn.scalar(text("SELECT count(*) FROM users WHERE role = 'admin'")) == 1
            assert conn.scalar(text("SELECT count(*) FROM storage_facilities")) == 2
            conn.execute(text("UPDATE zones SET name = 'Operator lab' WHERE name = 'Main Lab Zone'"))
            conn.execute(text("UPDATE sensors SET name = 'Operator probe' WHERE name = 'Lab Temperature Sensor'"))
            conn.execute(text("DELETE FROM digital_twin_devices WHERE device_id = 'greenhouse-temp-1'"))
            inventory_tables = ("zones", "sensors", "digital_twin_devices")
            before = {table: conn.execute(text(f"SELECT * FROM {table} ORDER BY id")).all() for table in inventory_tables}

        monkeypatch.setattr(database.settings, "bootstrap_admin_email", None)
        monkeypatch.setattr(database.settings, "bootstrap_admin_password", None)
        database.init_db()
        with engine.connect() as conn:
            for table, rows in before.items():
                assert conn.execute(text(f"SELECT * FROM {table} ORDER BY id")).all() == rows
    finally:
        engine.dispose()


def test_postgres_history_uses_tenant_device_time_index(monkeypatch, postgres_release):
    owner, app, _ = postgres_release("history")
    _upgrade(monkeypatch, owner)
    _, device_count = _init_app(monkeypatch, app)
    engine = create_engine(app, hide_parameters=True)
    owner_engine = create_engine(owner, hide_parameters=True)
    try:
        with engine.begin() as conn:
            result = conn.exec_driver_sql("""
                INSERT INTO digital_twin_telemetry (tenant_id, device_id, recorded_at, snapshot)
                SELECT device.tenant_id, device.id,
                    TIMESTAMP '2026-01-01' + sample.number * INTERVAL '1 second',
                    '{"source":"synthetic_release_drill"}'
                FROM digital_twin_devices AS device
                CROSS JOIN generate_series(1, 3500) AS sample(number)
            """)
            assert result.rowcount == device_count * 3500
            device_id, tenant_id = conn.execute(text("""
                SELECT id, tenant_id FROM digital_twin_devices ORDER BY id LIMIT 1
            """)).one()
        with owner_engine.begin() as conn:
            conn.exec_driver_sql("ANALYZE digital_twin_telemetry")

        statements = []

        @event.listens_for(engine, "before_cursor_execute")
        def record_history_query(_conn, _cursor, statement, parameters, _context, _many):
            if statement.lstrip().startswith("SELECT") and "FROM digital_twin_telemetry" in statement:
                statements.append((statement, parameters))

        with sessionmaker(bind=engine)() as db:
            history = list_device_history(
                device_id, limit=120, after=datetime(2026, 1, 1, 0, 30),
                current_user={"tenant_id": tenant_id}, db=db,
            )
            assert len(history["data"]) == 120
            statement, parameters = statements.pop()
            explain = db.connection().exec_driver_sql(
                "EXPLAIN (ANALYZE, FORMAT JSON) " + statement, parameters
            ).scalar_one()[0]
            scan = explain["Plan"]["Plans"][0]
            assert scan["Index Name"] == "ix_digital_twin_telemetry_tenant_device_time"
            assert "tenant_id" in scan["Index Cond"] and "device_id" in scan["Index Cond"]
            print(f"History plan at {device_count * 3500:,} synthetic samples: {explain['Execution Time']:.3f} ms")
    finally:
        owner_engine.dispose()
        engine.dispose()
