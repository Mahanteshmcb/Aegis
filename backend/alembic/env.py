from logging.config import fileConfig
from sqlalchemy import Column, MetaData, String, Table, engine_from_config, inspect, pool
from alembic import context
import os
import sys
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
import backend.models_db  # noqa: F401
import backend.models.safety  # noqa: F401
import backend.models.water  # noqa: F401
import backend.models.waste  # noqa: F401
import backend.models.digital_twin  # noqa: F401
import backend.models.estate_hierarchy  # noqa: F401
import backend.models_scene  # noqa: F401
from backend.models_db import Base  # noqa: E402
from backend.config import settings  # noqa: E402

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config
migration_database_url = os.environ.get("MIGRATION_DATABASE_URL") or settings.database_url
config.set_main_option("sqlalchemy.url", migration_database_url.replace("%", "%%"))

# Interpret the config file for Python logging.
if config.config_file_name and config.get_section("loggers"):
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

def run_migrations_offline():
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url, target_metadata=target_metadata, literal_binds=True, compare_type=True
    )
    with context.begin_transaction():
        context.run_migrations()

def run_migrations_online():
    connectable = engine_from_config(
        config.get_section(config.config_ini_section),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata, compare_type=True
        )
        with context.begin_transaction():
            if connection.dialect.name == "postgresql":
                # Historical revision IDs exceed Alembic 1.13's VARCHAR(32).
                inspector = inspect(connection)
                if not inspector.has_table("alembic_version"):
                    Table(
                        "alembic_version",
                        MetaData(),
                        Column("version_num", String(128), primary_key=True),
                    ).create(connection)
                else:
                    version_column = next(
                        column for column in inspector.get_columns("alembic_version")
                        if column["name"] == "version_num"
                    )
                    length = getattr(version_column["type"], "length", None)
                    if length is not None and length < 128:
                        connection.exec_driver_sql(
                            "ALTER TABLE alembic_version "
                            "ALTER COLUMN version_num TYPE VARCHAR(128)"
                        )
            context.run_migrations()

if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
