from pathlib import Path

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError


def expected_migration_heads() -> set[str]:
    repository_root = Path(__file__).resolve().parents[3]
    config = Config(str(repository_root / "backend" / "alembic.ini"))
    return set(ScriptDirectory.from_config(config).get_heads())


def check_database_ready(engine: Engine, expected_heads: set[str]) -> None:
    """Check connectivity and exact migration state without changing the schema."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            current_heads = set(MigrationContext.configure(connection).get_current_heads())
    except SQLAlchemyError:
        raise RuntimeError(
            "Database startup check failed; verify database availability and DATABASE_URL."
        ) from None

    if current_heads != expected_heads:
        if not current_heads:
            raise RuntimeError(
                "Database migrations are not applied; inspect the current revision and run the documented Alembic upgrade."
            )
        raise RuntimeError(
            "Database migration revision does not match this application; inspect the current revision before upgrading."
        )


def validate_production_database() -> None:
    from backend.app.core.database import get_engine

    check_database_ready(get_engine(), expected_migration_heads())
