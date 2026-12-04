from pathlib import Path
import importlib.util
import os
import sqlite3

from alembic.migration import MigrationContext
from alembic.operations import Operations
from backend import database
from backend.models_db import Tenant, User
from passlib.hash import bcrypt
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker


def test_default_seed_creates_login_user_and_inferred_zone(in_memory_db):
    database._seed_default_tenant_and_sample_data()

    with database.SessionLocal() as db:
        user = db.query(User).filter_by(email="admin@aegis.com").one()
        zone = db.query(database.Zone).filter_by(
            tenant_id=user.tenant_id,
            name="Main Lab Zone",
        ).one()

        assert user.role == "admin"
        assert zone.spatial_status == "inferred"
        assert zone.length_unit == "m"


def test_file_backed_startup_seed_commits_before_canonical_seed(monkeypatch, tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'startup-seed.db'}",
        connect_args={"check_same_thread": False, "timeout": 3},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", session_factory)
    database.Base.metadata.create_all(bind=engine)

    try:
        database._seed_default_tenant_and_sample_data()

        with session_factory() as db:
            user = db.query(User).filter_by(email="admin@aegis.com").one()
            assert user.role == "admin"
            assert bcrypt.verify("admin1234", user.hashed_password)
            assert db.query(Tenant).count() == 1
    finally:
        engine.dispose()


def test_postgres_engine_uses_bounded_pre_ping_pool(monkeypatch):
    monkeypatch.setattr(database.settings, "database_pool_size", 3)
    monkeypatch.setattr(database.settings, "database_max_overflow", 2)
    monkeypatch.setattr(database.settings, "database_pool_timeout_seconds", 10)
    monkeypatch.setattr(database.settings, "database_pool_recycle_seconds", 300)

    engine = database._create_postgres_engine(
        "postgresql+psycopg2://aegis:secret@localhost/aegis"
    )
    try:
        assert engine.pool.size() == 3
        assert engine.pool._max_overflow == 2
        assert engine.pool._timeout == 10
        assert engine.pool._recycle == 300
        assert engine.pool._pre_ping is True
        assert engine.pool.size() + engine.pool._max_overflow == 5
    finally:
        engine.dispose()


def test_clean_alembic_database_supports_seeded_app_startup(monkeypatch, tmp_path):
    from alembic import command
    from alembic.config import Config
    from pydantic import SecretStr

    db_url = f"sqlite:///{tmp_path / 'fresh-migrated-startup.db'}"
    monkeypatch.setattr(
        database.settings,
        "database_url",
        "postgresql+psycopg2://runtime:secret@localhost/aegis",
    )
    monkeypatch.setenv("MIGRATION_DATABASE_URL", db_url)
    monkeypatch.setattr(database.settings, "environment", "prod")
    monkeypatch.setattr(database.settings, "bootstrap_admin_email", "owner@example.com")
    monkeypatch.setattr(
        database.settings,
        "bootstrap_admin_password",
        SecretStr("initial-bootstrap-password"),
    )
    engine = database._create_sqlite_engine(db_url)
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", session_factory)
    alembic_config = Config(
        str(Path(__file__).parents[1] / "backend" / "alembic.ini")
    )

    try:
        command.upgrade(alembic_config, "head")
        tables_before_startup = set(inspect(engine).get_table_names())
        database.init_db()
        assert set(inspect(engine).get_table_names()) == tables_before_startup
        assert {"sessions", "auth_rate_limit_buckets"} <= tables_before_startup

        with session_factory() as db:
            user = db.query(User).filter_by(email="owner@example.com").one()
            assert user.role == "admin"
            assert bcrypt.verify("initial-bootstrap-password", user.hashed_password)
            assert db.query(database.Zone).count() > 0
            assert db.execute(
                text("SELECT COUNT(*) FROM digital_twin_devices")
            ).scalar_one() > 0

        with engine.connect() as connection:
            assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
    finally:
        engine.dispose()


def test_alembic_uses_migration_database_url_without_touching_runtime_database(
    monkeypatch,
    tmp_path,
):
    from alembic import command
    from alembic.config import Config

    runtime_db_path = tmp_path / "runtime-role.db"
    migration_db_path = tmp_path / "migration-role.db"
    monkeypatch.setattr(
        database.settings,
        "database_url",
        f"sqlite:///{runtime_db_path}",
    )
    monkeypatch.setenv(
        "MIGRATION_DATABASE_URL",
        f"sqlite:///{migration_db_path}",
    )
    alembic_config = Config(
        str(Path(__file__).parents[1] / "backend" / "alembic.ini")
    )

    command.upgrade(alembic_config, "head")

    with sqlite3.connect(migration_db_path) as connection:
        version = connection.execute(
            "SELECT version_num FROM alembic_version"
        ).fetchone()[0]
        assert version == "0034_scene_templates"
    assert not runtime_db_path.exists()


def test_schema_parity_migration_accepts_existing_metadata_created_tables(
    monkeypatch,
    tmp_path,
):
    from alembic import command
    from alembic.config import Config

    db_url = f"sqlite:///{tmp_path / 'legacy-metadata-schema.db'}"
    monkeypatch.setattr(database.settings, "database_url", db_url)
    monkeypatch.setenv("MIGRATION_DATABASE_URL", db_url)
    engine = database._create_sqlite_engine(db_url)
    database.Base.metadata.create_all(bind=engine)
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE alembic_version "
            "(version_num VARCHAR(32) NOT NULL PRIMARY KEY)"
        )
        connection.exec_driver_sql(
            "INSERT INTO alembic_version (version_num) "
            "VALUES ('0032_auth_rate_limit_buckets')"
        )
    alembic_config = Config(
        str(Path(__file__).parents[1] / "backend" / "alembic.ini")
    )

    try:
        command.upgrade(alembic_config, "head")
        with engine.connect() as connection:
            version = connection.exec_driver_sql(
                "SELECT version_num FROM alembic_version"
            ).scalar_one()
        assert version == "0034_scene_templates"
    finally:
        engine.dispose()


def test_scene_template_migration_accepts_existing_metadata_created_table(
    monkeypatch,
    tmp_path,
):
    from alembic import command
    from alembic.config import Config

    db_url = f"sqlite:///{tmp_path / 'existing-scene-templates.db'}"
    monkeypatch.setattr(database.settings, "database_url", db_url)
    monkeypatch.setenv("MIGRATION_DATABASE_URL", db_url)
    engine = database._create_sqlite_engine(db_url)
    database.Base.metadata.create_all(bind=engine)
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO tenants (id, name) VALUES (1, 'migration-test')"
        )
        connection.exec_driver_sql(
            "INSERT INTO scene_templates "
            "(tenant_id, template_type, name, category, config, created_at, updated_at) "
            "VALUES (1, 'device', 'Existing camera', 'security', '{}', "
            "'2026-12-04 00:00:00', '2026-12-04 00:00:00')"
        )
        connection.exec_driver_sql(
            "CREATE TABLE alembic_version "
            "(version_num VARCHAR(32) NOT NULL PRIMARY KEY)"
        )
        connection.exec_driver_sql(
            "INSERT INTO alembic_version (version_num) "
            "VALUES ('0033_production_schema_parity')"
        )
    alembic_config = Config(
        str(Path(__file__).parents[1] / "backend" / "alembic.ini")
    )

    try:
        command.upgrade(alembic_config, "head")
        with engine.connect() as connection:
            version = connection.exec_driver_sql(
                "SELECT version_num FROM alembic_version"
            ).scalar_one()
            template = connection.exec_driver_sql(
                "SELECT name FROM scene_templates WHERE tenant_id = 1"
            ).scalar_one()
        assert version == "0034_scene_templates"
        assert template == "Existing camera"
        assert "ix_scene_templates_tenant_id" in {
            index["name"] for index in inspect(engine).get_indexes("scene_templates")
        }
    finally:
        engine.dispose()


def test_partial_database_at_revision_0020_migrates_and_seeds_app(
    monkeypatch,
    tmp_path,
):
    from alembic import command
    from alembic.config import Config

    db_url = f"sqlite:///{tmp_path / 'partial-revision-0020.db'}"
    monkeypatch.setattr(database.settings, "database_url", db_url)
    engine = database._create_sqlite_engine(db_url)
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", session_factory)
    monkeypatch.setattr(database, "_create_sqlite_backup", lambda: None)
    alembic_config = Config(
        str(Path(__file__).parents[1] / "backend" / "alembic.ini")
    )

    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)"
            )
            connection.exec_driver_sql(
                "INSERT INTO alembic_version (version_num) "
                "VALUES ('0020_device_scene_models')"
            )

        command.upgrade(alembic_config, "head")
        database.init_db()

        with session_factory() as db:
            assert db.query(User).filter_by(email="admin@aegis.com").count() == 1
            assert db.query(database.Zone).count() > 0
        with engine.connect() as connection:
            assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
    finally:
        engine.dispose()


def test_sqlite_backup_retains_three_consistent_snapshots(monkeypatch, tmp_path):
    db_file = tmp_path / "aegis.db"
    with sqlite3.connect(db_file) as db:
        db.execute("CREATE TABLE backup_probe (value TEXT NOT NULL)")
        db.execute("INSERT INTO backup_probe (value) VALUES ('current')")

    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    for suffix in ("20261020_000000", "20261021_000000", "20261022_000000"):
        (backup_dir / f"aegis_{suffix}.db").write_bytes(b"old snapshot")
    stale_snapshot = backup_dir / "aegis_before_restore_20260828_190753.db"
    stale_snapshot.write_bytes(b"older snapshot")
    os.utime(stale_snapshot, (1, 1))
    stale_temporary = backup_dir / "aegis_20261024_000000.db.tmp"
    stale_temporary.write_bytes(b"incomplete snapshot")
    unrelated_file = backup_dir / "other_database.db"
    unrelated_file.write_bytes(b"leave untouched")

    monkeypatch.setattr(database.settings, "database_url", f"sqlite:///{db_file}")
    created_backup = database._create_sqlite_backup()

    assert created_backup is not None
    backups = sorted(backup_dir.glob("aegis_*.db"))
    assert len(backups) == 3
    assert Path(created_backup) in backups
    assert not stale_snapshot.exists()
    assert not stale_temporary.exists()
    assert unrelated_file.exists()
    with sqlite3.connect(created_backup) as snapshot:
        assert snapshot.execute("SELECT value FROM backup_probe").fetchone() == ("current",)


def test_spatial_orientation_migration_is_safe_to_retry(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'spatial-migration.db'}")
    migration_path = Path(__file__).parents[1] / "backend" / "alembic" / "versions" / "0016_spatial_orientation.py"
    spec = importlib.util.spec_from_file_location("spatial_orientation_migration", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE zones (id INTEGER PRIMARY KEY)")
        connection.exec_driver_sql(
            "CREATE TABLE digital_twin_devices (id INTEGER PRIMARY KEY, adapter_type VARCHAR(24) NOT NULL)"
        )
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            migration.upgrade()

        zone_columns = {column["name"] for column in inspect(connection).get_columns("zones")}
        device_columns = {column["name"] for column in inspect(connection).get_columns("digital_twin_devices")}

    assert "orientation" in zone_columns
    assert {"orientation", "spatial_status", "coordinate_system", "length_unit"} <= device_columns
    engine.dispose()


def test_device_position_provenance_migration_is_safe_to_retry(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'device-position-migration.db'}")
    migration_path = Path(__file__).parents[1] / "backend" / "alembic" / "versions" / "0017_device_position_provenance.py"
    spec = importlib.util.spec_from_file_location("device_position_provenance_migration", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE digital_twin_devices (id INTEGER PRIMARY KEY)")
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            migration.upgrade()
        columns = {column["name"] for column in inspect(connection).get_columns("digital_twin_devices")}

    assert "position_configured" in columns
    engine.dispose()


def test_device_commissioning_migration_marks_existing_devices_uncommissioned(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'device-commissioning.db'}")
    migration_path = Path(__file__).parents[1] / "backend" / "alembic" / "versions" / "0028_device_commissioning_state.py"
    spec = importlib.util.spec_from_file_location("device_commissioning_migration", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE digital_twin_devices (id INTEGER PRIMARY KEY)")
        connection.exec_driver_sql("CREATE TABLE automation_devices (id INTEGER PRIMARY KEY)")
        connection.exec_driver_sql("INSERT INTO digital_twin_devices (id) VALUES (1)")
        connection.exec_driver_sql("INSERT INTO automation_devices (id) VALUES (1)")
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
        digital_twin_commissioned = connection.exec_driver_sql(
            "SELECT commissioned FROM digital_twin_devices WHERE id = 1"
        ).scalar_one()
        automation_commissioned = connection.exec_driver_sql(
            "SELECT commissioned FROM automation_devices WHERE id = 1"
        ).scalar_one()

    assert digital_twin_commissioned == 0
    assert automation_commissioned == 0
    engine.dispose()


def test_legacy_schema_parity_migration_backfills_audit_tenants_and_allows_login_events(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'legacy-schema-parity.db'}")
    migration_path = Path(__file__).parents[1] / "backend" / "alembic" / "versions" / "0029_legacy_schema_parity.py"
    spec = importlib.util.spec_from_file_location("legacy_schema_parity_migration", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE tenants (id INTEGER PRIMARY KEY)")
        connection.exec_driver_sql("CREATE TABLE zones (id INTEGER PRIMARY KEY)")
        connection.exec_driver_sql(
            "CREATE TABLE sensors (id INTEGER PRIMARY KEY, tenant_id INTEGER NOT NULL)"
        )
        connection.exec_driver_sql(
            "CREATE TABLE audit_logs (id INTEGER PRIMARY KEY, sensor_id INTEGER NOT NULL, event_type VARCHAR(100))"
        )
        connection.exec_driver_sql(
            "CREATE TABLE telemetry_playback_sessions (id INTEGER PRIMARY KEY)"
        )
        connection.exec_driver_sql("INSERT INTO tenants (id) VALUES (1)")
        connection.exec_driver_sql(
            "INSERT INTO sensors (id, tenant_id) VALUES (10, 1)"
        )
        connection.exec_driver_sql(
            "INSERT INTO audit_logs (id, sensor_id, event_type) VALUES (20, 10, 'legacy')"
        )
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            migration.upgrade()

        inspector = inspect(connection)
        tenant_settings = {
            column["name"] for column in inspector.get_columns("tenants")
        }
        sensor_columns = {
            column["name"] for column in inspector.get_columns("sensors")
        }
        audit_columns = {
            column["name"]: column
            for column in inspector.get_columns("audit_logs")
        }
        zone_columns = {column["name"] for column in inspector.get_columns("zones")}
        playback_columns = {
            column["name"]
            for column in inspector.get_columns("telemetry_playback_sessions")
        }
        backfilled_tenant_id = connection.exec_driver_sql(
            "SELECT tenant_id FROM audit_logs WHERE id = 20"
        ).scalar_one()

        connection.exec_driver_sql(
            "INSERT INTO audit_logs (id, sensor_id, event_type, tenant_id) "
            "VALUES (21, NULL, 'login_success', 1)"
        )
        assert connection.exec_driver_sql(
            "SELECT COUNT(*) FROM audit_logs WHERE sensor_id IS NULL"
        ).scalar_one() == 1

        connection.exec_driver_sql("DELETE FROM audit_logs WHERE id = 21")
        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()

        downgraded_audit_columns = {
            column["name"] for column in inspect(connection).get_columns("audit_logs")
        }

    assert "settings" in tenant_settings
    assert {"name", "zone_id"} <= sensor_columns
    assert audit_columns["sensor_id"]["nullable"] is True
    assert backfilled_tenant_id == 1
    assert {"coordinates", "asset_ratio", "position_ratio", "target_metrics"} <= zone_columns
    assert {"recurring", "schedule_cron"} <= playback_columns
    assert "tenant_id" not in downgraded_audit_columns
    restored_sensor_id = next(
        column
        for column in inspect(engine).get_columns("audit_logs")
        if column["name"] == "sensor_id"
    )
    assert restored_sensor_id["nullable"] is False
    engine.dispose()


def test_zone_foreign_key_migration_repairs_legacy_references(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'zone-fk-migration.db'}")
    migration_path = Path(__file__).parents[1] / "backend" / "alembic" / "versions" / "0030_zone_foreign_key_alignment.py"
    spec = importlib.util.spec_from_file_location("zone_fk_migration", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with engine.begin() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=ON")
        connection.exec_driver_sql("CREATE TABLE tenants (id INTEGER PRIMARY KEY)")
        connection.exec_driver_sql("CREATE TABLE zones (id INTEGER PRIMARY KEY)")
        for table_name in ("digital_twin_devices", "irrigation_systems"):
            connection.exec_driver_sql(
                f"CREATE TABLE {table_name} ("
                "id INTEGER PRIMARY KEY, tenant_id INTEGER, zone_id INTEGER, "
                "FOREIGN KEY (tenant_id) REFERENCES tenants(id), "
                "FOREIGN KEY (zone_id) REFERENCES zones(zone_id))"
            )
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            migration.upgrade()

        for table_name in ("digital_twin_devices", "irrigation_systems"):
            zone_fk = next(
                foreign_key
                for foreign_key in inspect(connection).get_foreign_keys(table_name)
                if foreign_key["constrained_columns"] == ["zone_id"]
            )
            assert zone_fk["referred_table"] == "zones"
            assert zone_fk["referred_columns"] == ["id"]

        connection.exec_driver_sql("INSERT INTO tenants (id) VALUES (1)")
        connection.exec_driver_sql("INSERT INTO zones (id) VALUES (7)")
        connection.exec_driver_sql(
            "INSERT INTO digital_twin_devices (id, tenant_id, zone_id) VALUES (1, 1, 7)"
        )
        connection.exec_driver_sql(
            "INSERT INTO irrigation_systems (id, tenant_id, zone_id) VALUES (1, 1, 7)"
        )

    engine.dispose()


def test_scene_view_bookmarks_migration_is_safe_to_retry(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'scene-bookmarks-migration.db'}")
    migration_path = Path(__file__).parents[1] / "backend" / "alembic" / "versions" / "0018_scene_view_bookmarks.py"
    spec = importlib.util.spec_from_file_location("scene_view_bookmarks_migration", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE tenants (id INTEGER PRIMARY KEY)")
        connection.exec_driver_sql("CREATE TABLE users (id INTEGER PRIMARY KEY)")
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            migration.upgrade()

        inspector = inspect(connection)
        assert inspector.has_table("scene_view_bookmarks")
        columns = {column["name"] for column in inspector.get_columns("scene_view_bookmarks")}
        assert {"tenant_id", "user_id", "name", "view_state", "created_at", "updated_at"} <= columns
        assert any(
            constraint["name"] == "uq_scene_view_bookmarks_owner_name"
            for constraint in inspector.get_unique_constraints("scene_view_bookmarks")
        )

    engine.dispose()


def test_device_interlocks_migration_backfills_legacy_state_and_is_retryable(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'device-interlocks-migration.db'}")
    migration_path = Path(__file__).parents[1] / "backend" / "alembic" / "versions" / "0019_device_interlocks.py"
    spec = importlib.util.spec_from_file_location("device_interlocks_migration", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE digital_twin_devices (id INTEGER PRIMARY KEY, state JSON)"
        )
        connection.exec_driver_sql(
            "INSERT INTO digital_twin_devices (id, state) VALUES (1, '{\"interlocked\": true, \"interlock_reason\": \"Legacy guard\"}')"
        )
        connection.exec_driver_sql(
            "INSERT INTO digital_twin_devices (id, state) VALUES (2, '{\"interlocked\": false}')"
        )
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            migration.upgrade()

        columns = {column["name"] for column in inspect(connection).get_columns("digital_twin_devices")}
        locked = connection.exec_driver_sql(
            "SELECT interlocked, interlock_reason FROM digital_twin_devices WHERE id = 1"
        ).one()
        unlocked = connection.exec_driver_sql(
            "SELECT interlocked, interlock_reason FROM digital_twin_devices WHERE id = 2"
        ).one()

    assert {"interlocked", "interlock_reason", "interlock_updated_at"} <= columns
    assert locked == (1, "Legacy guard")
    assert unlocked == (0, None)
    engine.dispose()


def test_device_scene_model_migration_is_retryable(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'device-scene-model-migration.db'}")
    migration_path = Path(__file__).parents[1] / "backend" / "alembic" / "versions" / "0020_device_scene_models.py"
    spec = importlib.util.spec_from_file_location("device_scene_models_migration", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE digital_twin_devices (id INTEGER PRIMARY KEY)")
        connection.exec_driver_sql("INSERT INTO digital_twin_devices (id) VALUES (1)")
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            migration.upgrade()
        columns = {column["name"] for column in inspect(connection).get_columns("digital_twin_devices")}
        model = connection.exec_driver_sql(
            "SELECT scene_model FROM digital_twin_devices WHERE id = 1"
        ).scalar_one()

    assert "scene_model" in columns
    assert model == "procedural"
    engine.dispose()


def test_recommendation_feedback_migration_creates_and_drops_scoped_storage(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'recommendation-feedback-migration.db'}")
    migration_path = Path(__file__).parents[1] / "backend" / "alembic" / "versions" / "0022_recommendation_feedback.py"
    spec = importlib.util.spec_from_file_location("recommendation_feedback_migration", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE tenants (id INTEGER PRIMARY KEY)")
        connection.exec_driver_sql("CREATE TABLE users (id INTEGER PRIMARY KEY)")
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()

        inspector = inspect(connection)
        assert inspector.has_table("recommendation_feedback")
        columns = {column["name"] for column in inspector.get_columns("recommendation_feedback")}
        assert {
            "tenant_id",
            "actor_user_id",
            "recommendation_id",
            "action",
            "consent_to_evaluation",
            "evidence_references",
            "recommendation_snapshot",
            "correction_of_id",
            "retention_until",
        } <= columns

        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
        assert not inspect(connection).has_table("recommendation_feedback")
    engine.dispose()


def test_device_command_rate_limit_migration_adds_and_drops_timestamps(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'command-rate-limit-migration.db'}")
    migration_path = Path(__file__).parents[1] / "backend" / "alembic" / "versions" / "0023_device_command_rate_limit.py"
    spec = importlib.util.spec_from_file_location("device_command_rate_limit_migration", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE digital_twin_devices (id INTEGER PRIMARY KEY)")
        connection.exec_driver_sql("CREATE TABLE automation_devices (id INTEGER PRIMARY KEY)")
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()

        assert "last_command_at" in {
            column["name"] for column in inspect(connection).get_columns("digital_twin_devices")
        }
        assert "last_command_at" in {
            column["name"] for column in inspect(connection).get_columns("automation_devices")
        }

        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
        assert "last_command_at" not in {
            column["name"] for column in inspect(connection).get_columns("digital_twin_devices")
        }
        assert "last_command_at" not in {
            column["name"] for column in inspect(connection).get_columns("automation_devices")
        }
    engine.dispose()


def test_session_family_id_migration_adds_and_drops_column(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'session-family-migration.db'}")
    migration_path = (
        Path(__file__).parents[1]
        / "backend"
        / "alembic"
        / "versions"
        / "0031_session_family_id.py"
    )
    spec = importlib.util.spec_from_file_location("session_family_id_migration", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE sessions (id INTEGER PRIMARY KEY)")
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()

        assert "family_id" in {
            column["name"] for column in inspect(connection).get_columns("sessions")
        }
        assert "ix_sessions_family_id" in {
            index["name"] for index in inspect(connection).get_indexes("sessions")
        }

        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
        assert "family_id" not in {
            column["name"] for column in inspect(connection).get_columns("sessions")
        }
    engine.dispose()


def test_auth_rate_limit_migration_adds_and_drops_bucket_table(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'auth-rate-limit-migration.db'}")
    migration_path = (
        Path(__file__).parents[1]
        / "backend"
        / "alembic"
        / "versions"
        / "0032_auth_rate_limit_buckets.py"
    )
    spec = importlib.util.spec_from_file_location("auth_rate_limit_migration", migration_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()

        assert inspect(connection).has_table("auth_rate_limit_buckets")
        assert "ix_auth_rate_limit_buckets_reset_at" in {
            index["name"]
            for index in inspect(connection).get_indexes("auth_rate_limit_buckets")
        }

        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
        assert not inspect(connection).has_table("auth_rate_limit_buckets")
    engine.dispose()


def test_automation_job_confirmation_migration_defaults_existing_jobs_to_unconfirmed(
    tmp_path,
):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'automation-job-confirmation-migration.db'}"
    )
    migration_path = (
        Path(__file__).parents[1]
        / "backend"
        / "alembic"
        / "versions"
        / "0024_automation_job_confirmation.py"
    )
    spec = importlib.util.spec_from_file_location(
        "automation_job_confirmation_migration",
        migration_path,
    )
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE automation_jobs (id INTEGER PRIMARY KEY, name TEXT)"
        )
        connection.exec_driver_sql(
            "INSERT INTO automation_jobs (id, name) VALUES (1, 'existing')"
        )
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()

        assert connection.exec_driver_sql(
            "SELECT operator_confirmed FROM automation_jobs WHERE id = 1"
        ).scalar_one() in (False, 0)

        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
        assert "operator_confirmed" not in {
            column["name"] for column in inspect(connection).get_columns("automation_jobs")
        }
    engine.dispose()


def test_scheduled_robot_task_confirmation_migration_defaults_to_unconfirmed(
    tmp_path,
):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'scheduled-robot-confirmation-migration.db'}"
    )
    migration_path = (
        Path(__file__).parents[1]
        / "backend"
        / "alembic"
        / "versions"
        / "0025_scheduled_robot_task_confirmation.py"
    )
    spec = importlib.util.spec_from_file_location(
        "scheduled_robot_task_confirmation_migration",
        migration_path,
    )
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE scheduled_robotic_tasks (id INTEGER PRIMARY KEY, task_id TEXT)"
        )
        connection.exec_driver_sql(
            "INSERT INTO scheduled_robotic_tasks (id, task_id) VALUES (1, 'existing')"
        )
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()

        assert connection.exec_driver_sql(
            "SELECT operator_confirmed FROM scheduled_robotic_tasks WHERE id = 1"
        ).scalar_one() in (False, 0)

        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
        assert "operator_confirmed" not in {
            column["name"]
            for column in inspect(connection).get_columns("scheduled_robotic_tasks")
        }
    engine.dispose()


def test_execution_log_migration_allows_standalone_equipment_records(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'execution-log-optional-job-migration.db'}"
    )
    migration_path = (
        Path(__file__).parents[1]
        / "backend"
        / "alembic"
        / "versions"
        / "0026_optional_execution_log_job.py"
    )
    spec = importlib.util.spec_from_file_location(
        "execution_log_optional_job_migration",
        migration_path,
    )
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE automation_execution_logs (id INTEGER PRIMARY KEY, job_id INTEGER NOT NULL)"
        )
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()

        assert next(
            column for column in inspect(connection).get_columns(
                "automation_execution_logs"
            )
            if column["name"] == "job_id"
        )["nullable"] is True
        connection.exec_driver_sql(
            "INSERT INTO automation_execution_logs (job_id) VALUES (NULL)"
        )

        connection.exec_driver_sql(
            "DELETE FROM automation_execution_logs WHERE job_id IS NULL"
        )
        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
        assert next(
            column for column in inspect(connection).get_columns(
                "automation_execution_logs"
            )
            if column["name"] == "job_id"
        )["nullable"] is False
    engine.dispose()


def test_hvac_schedule_confirmation_migration_defaults_to_unconfirmed(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'hvac-schedule-confirmation-migration.db'}"
    )
    migration_path = (
        Path(__file__).parents[1]
        / "backend"
        / "alembic"
        / "versions"
        / "0027_hvac_schedule_confirmation.py"
    )
    spec = importlib.util.spec_from_file_location(
        "hvac_schedule_confirmation_migration",
        migration_path,
    )
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE hvac_schedules (id INTEGER PRIMARY KEY, name TEXT)"
        )
        connection.exec_driver_sql(
            "INSERT INTO hvac_schedules (id, name) VALUES (1, 'existing')"
        )
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()

        assert connection.exec_driver_sql(
            "SELECT operator_confirmed FROM hvac_schedules WHERE id = 1"
        ).scalar_one() in (False, 0)

        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
        assert "operator_confirmed" not in {
            column["name"]
            for column in inspect(connection).get_columns("hvac_schedules")
        }
    engine.dispose()


def test_optional_device_migrations_support_fresh_and_retried_schemas(tmp_path):
    versions_dir = Path(__file__).parents[1] / "backend" / "alembic" / "versions"
    migration_files = (
        "0023_device_command_rate_limit.py",
        "0024_automation_job_confirmation.py",
        "0025_scheduled_robot_task_confirmation.py",
        "0026_optional_execution_log_job.py",
        "0027_hvac_schedule_confirmation.py",
        "0028_device_commissioning_state.py",
    )
    migrations = []
    for index, filename in enumerate(migration_files):
        migration_path = versions_dir / filename
        spec = importlib.util.spec_from_file_location(
            f"optional_device_migration_{index}",
            migration_path,
        )
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        migrations.append(migration)

    engine = create_engine(f"sqlite:///{tmp_path / 'fresh-migrations.db'}")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE digital_twin_devices (id INTEGER PRIMARY KEY)"
        )
        with Operations.context(MigrationContext.configure(connection)):
            for migration in migrations:
                migration.upgrade()
            for migration in migrations:
                migration.upgrade()

        device_columns = {
            column["name"]
            for column in inspect(connection).get_columns("digital_twin_devices")
        }
        assert {"last_command_at", "commissioned"} <= device_columns
        assert not inspect(connection).has_table("automation_devices")

        with Operations.context(MigrationContext.configure(connection)):
            for migration in reversed(migrations):
                migration.downgrade()
            for migration in reversed(migrations):
                migration.downgrade()

        device_columns = {
            column["name"]
            for column in inspect(connection).get_columns("digital_twin_devices")
        }
        assert not {"last_command_at", "commissioned"} & device_columns
    engine.dispose()


def test_hvac_schedule_confirmation_migration_defaults_to_unconfirmed(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'hvac-schedule-confirmation-migration.db'}"
    )
    migration_path = (
        Path(__file__).parents[1]
        / "backend"
        / "alembic"
        / "versions"
        / "0027_hvac_schedule_confirmation.py"
    )
    spec = importlib.util.spec_from_file_location(
        "hvac_schedule_confirmation_migration",
        migration_path,
    )
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE hvac_schedules (id INTEGER PRIMARY KEY, name TEXT)"
        )
        connection.exec_driver_sql(
            "INSERT INTO hvac_schedules (id, name) VALUES (1, 'existing')"
        )
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()

        assert connection.exec_driver_sql(
            "SELECT operator_confirmed FROM hvac_schedules WHERE id = 1"
        ).scalar_one() in (False, 0)

        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
        assert "operator_confirmed" not in {
            column["name"] for column in inspect(connection).get_columns("hvac_schedules")
        }
    engine.dispose()
