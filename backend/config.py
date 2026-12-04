"""
Aegis Backend - Configuration Management
Supports dev, test, and production configurations with Pydantic.
"""

from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent

class Settings(BaseSettings):
    """Application settings from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        populate_by_name=True,
        extra="ignore",
    )

    # App Configuration
    app_name: str = "Aegis"
    app_version: str = "0.1.0"
    environment: Literal["dev", "test", "prod"] = "dev"
    debug: bool = False

    # Server Configuration
    server_host: str = "127.0.0.1"
    server_port: int = 8001

    # Database Configuration
    # Example for PostgreSQL: "postgresql+psycopg2://user:password@localhost:5432/aegis"
    database_url: str = "sqlite:///./aegis.db"
    sqlalchemy_echo: bool = False
    database_pool_size: int = Field(
        default=3,
        ge=1,
        le=10,
        validation_alias="AEGIS_DB_POOL_SIZE",
    )
    database_max_overflow: int = Field(
        default=2,
        ge=0,
        le=10,
        validation_alias="AEGIS_DB_MAX_OVERFLOW",
    )
    database_pool_timeout_seconds: float = Field(
        default=10,
        ge=1,
        le=60,
        validation_alias="AEGIS_DB_POOL_TIMEOUT_SECONDS",
    )
    database_pool_recycle_seconds: int = Field(
        default=300,
        ge=60,
        le=3600,
        validation_alias="AEGIS_DB_POOL_RECYCLE_SECONDS",
    )

    # JWT Configuration
    jwt_secret_key: str = "your-secret-key-change-in-prod"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 15
    jwt_refresh_token_expire_days: int = 7

    # CORS Configuration
    cors_origins: list[str] = ["http://localhost:3000", "http://localhost:8001"]
    cors_allow_credentials: bool = True
    cors_allow_methods: list[str] = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
    cors_allow_headers: list[str] = ["Authorization", "Content-Type", "Accept", "X-Requested-With", "X-CSRF-Token"]
    allowed_hosts: list[str] = Field(
        default=["*"],
        validation_alias="AEGIS_ALLOWED_HOSTS",
    )

    # Optional one-time first-admin bootstrap for an empty production database.
    bootstrap_admin_email: str | None = Field(
        default=None,
        validation_alias="AEGIS_BOOTSTRAP_ADMIN_EMAIL",
    )
    bootstrap_admin_password: SecretStr | None = Field(
        default=None,
        validation_alias="AEGIS_BOOTSTRAP_ADMIN_PASSWORD",
    )

    # Vryndara Configuration
    vryndara_host: str = "localhost"
    vryndara_port: int = 50051
    vryndara_timeout: int = 5
    vryndara_fallback_enabled: bool = True

    # Robotics Configuration
    robotics_host: str = "localhost"
    robotics_port: int = 50053
    robotics_timeout: int = 5
    robotics_fallback_enabled: bool = True

    # gRPC Performance Configuration
    sensor_host: str = "localhost"
    sensor_port: int = 50052
    sensor_timeout: float = 5.0
    grpc_max_workers: int = 10
    grpc_keepalive_time_ms: int = 30000
    grpc_keepalive_timeout_ms: int = 5000
    grpc_max_concurrent_streams: int = 100
    grpc_compression_enabled: bool = True
    grpc_root_certificates: str | None = None
    grpc_client_certificate: str | None = None
    grpc_client_private_key: str | None = None
    grpc_server_certificate: str | None = None
    grpc_server_private_key: str | None = None
    grpc_client_ca: str | None = None

    # Load Testing Configuration
    load_test_concurrent_users: int = 50
    load_test_duration_seconds: int = 60
    load_test_ramp_up_seconds: int = 10

    # Logging Configuration
    log_level: str = "INFO"
    digital_twin_media_dir: str = str(BASE_DIR / "storage" / "digital-twin-media")
    digital_twin_media_uploads_enabled: bool = Field(
        default=True,
        validation_alias="AEGIS_DIGITAL_TWIN_MEDIA_UPLOADS_ENABLED",
    )
    digital_twin_media_persistent_storage: bool = Field(
        default=False,
        validation_alias="AEGIS_DIGITAL_TWIN_MEDIA_PERSISTENT_STORAGE",
    )
    digital_twin_media_retention_days: int = Field(default=30, ge=1, le=3650)
    digital_twin_telemetry_retention_days: int = Field(default=90, ge=1, le=3650)
    digital_twin_media_max_bytes: int = Field(default=25 * 1024 * 1024, ge=1, le=1024 * 1024 * 1024)
    backup_heartbeat_path: str | None = Field(
        default=None,
        validation_alias="AEGIS_BACKUP_HEARTBEAT_PATH",
    )
    arduino_gateway_url: str = Field(
        default="http://127.0.0.1:8765",
        validation_alias="AEGIS_ARDUINO_GATEWAY_URL",
    )
    physical_control_enabled: bool = Field(
        default=False,
        validation_alias="AEGIS_PHYSICAL_CONTROL_ENABLED",
    )
    arduino_gateway_enabled: bool = Field(
        default=False,
        validation_alias="AEGIS_ARDUINO_GATEWAY_ENABLED",
    )
    arduino_gateway_token: SecretStr | None = Field(
        default=None,
        validation_alias="AEGIS_ARDUINO_GATEWAY_TOKEN",
    )
    arduino_gateway_timeout_seconds: float = Field(
        default=4.0,
        ge=0.5,
        le=15.0,
        validation_alias="AEGIS_ARDUINO_GATEWAY_TIMEOUT_SECONDS",
    )

    @model_validator(mode="after")
    def validate_production_configuration(self) -> "Settings":
        if self.arduino_gateway_enabled and not self.physical_control_enabled:
            raise ValueError(
                "AEGIS_PHYSICAL_CONTROL_ENABLED must be true when the Arduino gateway is enabled"
            )
        if self.environment != "prod":
            return self

        errors: list[str] = []
        if len(self.jwt_secret_key.strip()) < 32:
            errors.append("JWT_SECRET_KEY must contain at least 32 characters")
        if self.debug:
            errors.append("DEBUG must be false in production")
        if self.sqlalchemy_echo:
            errors.append("SQLALCHEMY_ECHO must be false in production")
        database_scheme = urlsplit(self.database_url).scheme.lower()
        if database_scheme not in {
            "postgresql",
            "postgresql+psycopg",
            "postgresql+psycopg2",
        }:
            errors.append("DATABASE_URL must use PostgreSQL in production")
        parsed_origins = [urlsplit(origin) for origin in self.cors_origins]
        if not parsed_origins or any(
            origin.scheme.lower() != "https"
            or not origin.netloc
            or origin.path
            or origin.query
            or origin.fragment
            for origin in parsed_origins
        ):
            errors.append("CORS_ORIGINS must contain explicit HTTPS origins in production")
        invalid_hosts = []
        for host in self.allowed_hosts:
            try:
                parsed_host = urlsplit(f"//{host}")
                if (
                    not host
                    or host != host.strip()
                    or "*" in host
                    or not parsed_host.hostname
                    or parsed_host.netloc != host
                    or parsed_host.port is not None
                    or parsed_host.path
                    or parsed_host.query
                    or parsed_host.fragment
                ):
                    invalid_hosts.append(host)
            except ValueError:
                invalid_hosts.append(host)
        if not self.allowed_hosts or invalid_hosts:
            errors.append("AEGIS_ALLOWED_HOSTS must contain explicit hostnames without wildcards or ports")
        if "*" in self.cors_allow_methods or "*" in self.cors_allow_headers:
            errors.append("CORS methods and headers must be explicitly restricted in production")
        if (
            self.digital_twin_media_uploads_enabled
            and not self.digital_twin_media_persistent_storage
        ):
            errors.append(
                "AEGIS_DIGITAL_TWIN_MEDIA_PERSISTENT_STORAGE must be true before camera media uploads are enabled in production"
            )

        bootstrap_email = bool(self.bootstrap_admin_email and self.bootstrap_admin_email.strip())
        bootstrap_password_value = (
            self.bootstrap_admin_password.get_secret_value()
            if self.bootstrap_admin_password is not None
            else ""
        )
        bootstrap_password = bool(bootstrap_password_value)
        if bootstrap_email != bootstrap_password:
            errors.append("Both bootstrap admin email and password must be configured together")
        if bootstrap_password and len(bootstrap_password_value) < 16:
            errors.append("AEGIS_BOOTSTRAP_ADMIN_PASSWORD must contain at least 16 characters")

        if errors:
            raise ValueError("; ".join(errors))
        return self


def get_settings() -> Settings:
    """Get application settings (singleton)."""
    settings = Settings()

    if settings.environment != "prod" and (
        not settings.jwt_secret_key or not settings.jwt_secret_key.strip()
    ):
        settings.jwt_secret_key = "aegis-dev-secret-key"

    if settings.database_url.startswith("sqlite:///"):
        sqlite_path = settings.database_url[len("sqlite:///"):]
        if sqlite_path and not Path(sqlite_path).is_absolute():
            absolute_path = (BASE_DIR / sqlite_path).resolve()
            settings.database_url = f"sqlite:///{absolute_path.as_posix()}"

    return settings


# Global settings instance
settings = get_settings()
