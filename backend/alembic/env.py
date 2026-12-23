from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, inspect, pool, text

from backend.alembic.version_table import VERSION_COLUMN_LENGTH, TwiggyPostgresqlImpl
from backend.app.core.config import get_settings
from backend.app.models import Base

config = context.config
database_url = get_settings().database_url
config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _is_revision_writing_command() -> bool:
    command = getattr(getattr(config, "cmd_opts", None), "cmd", None)
    return bool(
        isinstance(command, tuple)
        and command
        and getattr(command[0], "__name__", "") in {"upgrade", "stamp"}
    )


def _widen_existing_version_table(connection) -> None:
    if connection.dialect.name != "postgresql":
        return
    inspector = inspect(connection)
    if not inspector.has_table("alembic_version"):
        return
    version_column = next(
        (
            column
            for column in inspector.get_columns("alembic_version")
            if column["name"] == "version_num"
        ),
        None,
    )
    current_length = getattr(version_column["type"], "length", None) if version_column else None
    if current_length is not None and current_length < VERSION_COLUMN_LENGTH:
        connection.execute(
            text(
                "ALTER TABLE alembic_version "
                f"ALTER COLUMN version_num TYPE VARCHAR({VERSION_COLUMN_LENGTH})"
            )
        )


def run_migrations_offline() -> None:
    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        if _is_revision_writing_command():
            _widen_existing_version_table(connection)
            # Inspector queries autobegin a SQLAlchemy transaction. Finish the
            # preflight transaction so Alembic can own and commit migration DDL.
            connection.commit()
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
