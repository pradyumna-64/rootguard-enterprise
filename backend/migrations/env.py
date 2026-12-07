import os
import logging
from logging.config import fileConfig
from alembic import context
from alembic.operations import Operations
from sqlalchemy import (
    Column,
    MetaData,
    PrimaryKeyConstraint,
    String,
    Table,
    engine_from_config,
    inspect,
    pool,
)

from app.core.config import normalize_database_url, settings
from app.db.session import Base

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name:
    fileConfig(config.config_file_name)

logger = logging.getLogger("alembic.env")

# Set database URL dynamically from environment / application settings (normalizing postgres:// and escaping %)
resolved_db_url = normalize_database_url(os.getenv("DATABASE_URL")) or settings.DATABASE_URL or ""
config.set_main_option("sqlalchemy.url", resolved_db_url.replace("%", "%%"))

target_metadata = Base.metadata

MIN_ALEMBIC_VERSION_LENGTH = 128


def _ensure_postgresql_alembic_version_width(connection, migration_context) -> None:
    """Ensure PostgreSQL alembic_version.version_num can store long revision IDs."""
    if connection.dialect.name != "postgresql":
        return
    if migration_context.as_sql or migration_context.opts.get("dont_mutate", False):
        return

    version_table = migration_context.version_table
    version_schema = migration_context.version_table_schema
    inspector = inspect(connection)

    if not inspector.has_table(version_table, schema=version_schema):
        version_table_def = Table(
            version_table,
            MetaData(),
            Column("version_num", String(MIN_ALEMBIC_VERSION_LENGTH), nullable=False),
            schema=version_schema,
        )
        if migration_context.opts.get("version_table_pk", True):
            version_table_def.append_constraint(
                PrimaryKeyConstraint("version_num", name=f"{version_table}_pkc")
            )
        version_table_def.create(connection, checkfirst=True)
        return

    columns = inspector.get_columns(version_table, schema=version_schema)
    version_col = next((col for col in columns if col["name"] == "version_num"), None)
    if version_col is None:
        return

    current_length = getattr(version_col.get("type"), "length", None)
    if isinstance(current_length, int) and current_length < MIN_ALEMBIC_VERSION_LENGTH:
        Operations(migration_context).alter_column(
            version_table,
            "version_num",
            type_=String(MIN_ALEMBIC_VERSION_LENGTH),
            existing_type=version_col["type"],
            schema=version_schema,
        )


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata
        )

        with context.begin_transaction():
            _ensure_postgresql_alembic_version_width(connection, context.get_context())
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
