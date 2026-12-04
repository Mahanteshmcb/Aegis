import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from passlib.hash import bcrypt
from pydantic import SecretStr, ValidationError
from sqlalchemy import create_engine, text

from backend import database
from backend.config import Settings
from backend.middleware import setup_cors_middleware, setup_production_security_middleware


def _production_settings(**overrides):
    values = {
        "environment": "prod",
        "database_url": "postgresql+psycopg2://aegis:secret@db/aegis",
        "jwt_secret_key": "a" * 40,
        "cors_origins": ["https://aegis.example"],
        "cors_allow_methods": ["GET", "POST"],
        "cors_allow_headers": ["Authorization", "Content-Type"],
        "allowed_hosts": ["api.aegis.example", "localhost", "127.0.0.1"],
        "digital_twin_media_uploads_enabled": True,
        "digital_twin_media_persistent_storage": True,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_production_settings_require_strong_secrets_and_restricted_origins():
    settings = _production_settings()

    assert settings.environment == "prod"
    assert not settings.debug
    assert not settings.sqlalchemy_echo

    invalid_cases = [
        ({"jwt_secret_key": "short"}, "JWT_SECRET_KEY"),
        ({"database_url": "sqlite:///./aegis.db"}, "PostgreSQL"),
        ({"debug": True}, "DEBUG must be false"),
        ({"cors_origins": ["http://aegis.example"]}, "HTTPS origins"),
        ({"cors_allow_methods": ["*"]}, "explicitly restricted"),
        ({"allowed_hosts": ["*"]}, "AEGIS_ALLOWED_HOSTS"),
        ({"allowed_hosts": ["https://aegis.example"]}, "AEGIS_ALLOWED_HOSTS"),
        ({"allowed_hosts": ["api.aegis.example:8443"]}, "AEGIS_ALLOWED_HOSTS"),
        (
            {"arduino_gateway_enabled": True},
            "AEGIS_PHYSICAL_CONTROL_ENABLED",
        ),
    ]
    for overrides, message in invalid_cases:
        with pytest.raises(ValidationError, match=message):
            _production_settings(**overrides)


def test_production_media_uploads_require_declared_persistent_storage():
    with pytest.raises(
        ValidationError,
        match="AEGIS_DIGITAL_TWIN_MEDIA_PERSISTENT_STORAGE",
    ):
        _production_settings(digital_twin_media_persistent_storage=False)

    with pytest.raises(ValidationError, match="AEGIS_ALLOWED_HOSTS"):
        _production_settings(allowed_hosts=[])

    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        Settings(
            _env_file=None,
            environment="prod",
            database_url="postgresql+psycopg2://aegis:secret@db/aegis",
        )


def test_development_cors_returns_explicit_origin_for_credentialed_requests(monkeypatch):
    from backend.config import settings

    monkeypatch.setattr(settings, "environment", "dev")
    app = FastAPI()
    setup_cors_middleware(app)

    @app.get("/")
    def root():
        return {"ok": True}

    response = TestClient(app).get("/", headers={"origin": "http://localhost:3000"})

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert response.headers["access-control-allow-credentials"] == "true"


def test_production_cors_uses_configured_https_origins_and_restricted_headers(monkeypatch):
    from backend.config import settings

    monkeypatch.setattr(settings, "environment", "prod")
    monkeypatch.setattr(settings, "cors_origins", ["https://dashboard.example"])
    monkeypatch.setattr(settings, "cors_allow_methods", ["GET", "POST"])
    monkeypatch.setattr(settings, "cors_allow_headers", Settings.model_fields["cors_allow_headers"].default)
    app = FastAPI()
    setup_cors_middleware(app)

    @app.get("/")
    def root():
        return {"ok": True}

    client = TestClient(app)
    allowed = client.options(
        "/",
        headers={
            "origin": "https://dashboard.example",
            "access-control-request-method": "POST",
            "access-control-request-headers": "authorization,x-csrf-token",
        },
    )
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "https://dashboard.example"
    assert "POST" in allowed.headers["access-control-allow-methods"]
    assert "authorization" in allowed.headers["access-control-allow-headers"].lower()
    assert "x-csrf-token" in allowed.headers["access-control-allow-headers"].lower()

    denied = client.options(
        "/",
        headers={
            "origin": "https://untrusted.example",
            "access-control-request-method": "POST",
            "access-control-request-headers": "authorization",
        },
    )
    assert denied.status_code == 400
    assert "access-control-allow-origin" not in denied.headers

    denied_method = client.options(
        "/",
        headers={
            "origin": "https://dashboard.example",
            "access-control-request-method": "PATCH",
        },
    )
    assert denied_method.status_code == 400

    denied_header = client.options(
        "/",
        headers={
            "origin": "https://dashboard.example",
            "access-control-request-method": "POST",
            "access-control-request-headers": "x-unsafe",
        },
    )
    assert denied_header.status_code == 400


def test_production_host_middleware_accepts_only_allowlisted_hosts(monkeypatch):
    from backend.config import settings

    monkeypatch.setattr(settings, "allowed_hosts", ["api.aegis.example", "127.0.0.1"])
    app = FastAPI()
    setup_production_security_middleware(app)

    @app.get("/")
    def root():
        return {"ok": True}

    client = TestClient(app)
    assert client.get("/", headers={"host": "api.aegis.example"}).status_code == 200
    assert client.get("/", headers={"host": "127.0.0.1:8001"}).status_code == 200
    assert client.get("/", headers={"host": "untrusted.example"}).status_code == 400


def test_production_seed_requires_bootstrap_admin(monkeypatch, tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'production-bootstrap.db'}")
    monkeypatch.setattr(database, "engine", engine)
    database.Base.metadata.create_all(bind=engine)
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE alembic_version "
            "(version_num VARCHAR(32) NOT NULL PRIMARY KEY)"
        )
    monkeypatch.setattr(database.settings, "environment", "prod")
    monkeypatch.setattr(database.settings, "bootstrap_admin_email", None)
    monkeypatch.setattr(database.settings, "bootstrap_admin_password", None)

    try:
        with pytest.raises(RuntimeError, match="no tenant administrator"):
            database.init_db()

        with engine.connect() as connection:
            assert connection.execute(text("SELECT COUNT(*) FROM tenants")).scalar_one() == 0

        monkeypatch.setattr(database.settings, "environment", "dev")
        database._seed_default_tenant_and_sample_data()
        monkeypatch.setattr(database.settings, "environment", "prod")
        with pytest.raises(RuntimeError, match="development default administrator password"):
            database.init_db()
    finally:
        engine.dispose()


def test_production_init_requires_alembic_without_creating_tables(
    monkeypatch,
    tmp_path,
):
    engine = create_engine(f"sqlite:///{tmp_path / 'unmigrated-production.db'}")
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database.settings, "environment", "prod")

    try:
        with pytest.raises(RuntimeError, match="run `alembic upgrade head`"):
            database.init_db()
        assert not database.inspect(engine).has_table("tenants")
    finally:
        engine.dispose()


def test_production_seed_uses_bootstrap_once_without_resetting_password(
    monkeypatch, tmp_path
):
    engine = create_engine(f"sqlite:///{tmp_path / 'production-bootstrap.db'}")
    monkeypatch.setattr(database, "engine", engine)
    database.Base.metadata.create_all(bind=engine)
    monkeypatch.setattr(database.settings, "environment", "prod")
    monkeypatch.setattr(database.settings, "bootstrap_admin_email", "owner@fixture.invalid")
    monkeypatch.setattr(
        database.settings,
        "bootstrap_admin_password",
        SecretStr("initial-bootstrap-password"),
    )

    try:
        with pytest.raises(RuntimeError, match="AEGIS_BOOTSTRAP_ADMIN_EMAIL must be a valid email address"):
            database._seed_default_tenant_and_sample_data()
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT COUNT(*) FROM tenants")) == 0
            assert connection.scalar(text("SELECT COUNT(*) FROM users")) == 0

        monkeypatch.setattr(database.settings, "bootstrap_admin_email", "owner@example.com")
        database._seed_default_tenant_and_sample_data()
        monkeypatch.setattr(
            database.settings,
            "bootstrap_admin_password",
            SecretStr("replacement-bootstrap-password"),
        )
        database._seed_default_tenant_and_sample_data()

        with engine.connect() as connection:
            row = connection.execute(
                text("SELECT email, hashed_password FROM users WHERE role = 'admin'")
            ).one()
            admin_count = connection.execute(
                text("SELECT COUNT(*) FROM users WHERE role = 'admin'")
            ).scalar_one()

        assert row.email == "owner@example.com"
        assert bcrypt.verify("initial-bootstrap-password", row.hashed_password)
        assert not bcrypt.verify("replacement-bootstrap-password", row.hashed_password)
        assert admin_count == 1
    finally:
        engine.dispose()
