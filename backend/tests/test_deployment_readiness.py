import pytest
from sqlalchemy import create_engine, text
from fastapi.testclient import TestClient

from backend.alembic.version_table import VERSION_COLUMN_LENGTH, make_version_table
from backend.app.core.config import Settings
from backend.app.core.deployment_checks import check_database_ready, expected_migration_heads


def test_database_readiness_accepts_current_migration_revision():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"))
        connection.execute(
            text("INSERT INTO alembic_version (version_num) VALUES (:revision)"),
            {"revision": "0016_recommendation_feedback"},
        )
    check_database_ready(engine, {"0016_recommendation_feedback"})
    engine.dispose()


def test_database_readiness_rejects_missing_migrations_without_schema_changes():
    engine = create_engine("sqlite://")
    with pytest.raises(RuntimeError, match="migrations are not applied"):
        check_database_ready(engine, {"0016_recommendation_feedback"})
    with engine.connect() as connection:
        assert connection.execute(
            text("SELECT name FROM sqlite_master WHERE type='table'")
        ).all() == []
    engine.dispose()


def test_database_readiness_rejects_outdated_revision():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"))
        connection.execute(text("INSERT INTO alembic_version (version_num) VALUES ('0015_user_favorites')"))
    with pytest.raises(RuntimeError, match="revision does not match"):
        check_database_ready(engine, {"0016_recommendation_feedback"})
    engine.dispose()


def test_expected_migration_heads_reads_existing_alembic_history():
    assert expected_migration_heads() == {"0016_recommendation_feedback"}


def test_alembic_version_storage_supports_long_existing_revision_ids():
    table = make_version_table("alembic_version", None, True)
    assert table.c.version_num.type.length == VERSION_COLUMN_LENGTH == 128
    assert len("0004_dish_allergen_information_completeness") > 32


def test_production_configuration_rejects_development_database_defaults():
    with pytest.raises(ValueError, match="DATABASE_URL"):
        Settings(
            environment="production",
            jwt_secret_key="safe-looking-long-secret-value-123456789",
            cors_allowed_origins="",
            mcp_allowed_hosts="api.twiggy.test",
            mcp_allowed_origins="",
        )


def test_production_configuration_rejects_wildcard_cors():
    with pytest.raises(ValueError, match="wildcard"):
        Settings(
            environment="production",
            jwt_secret_key="safe-looking-long-secret-value-123456789",
            database_url="postgresql+psycopg://user:strong-db-pass-123456@db:5432/app",
            cors_allowed_origins="*",
            mcp_allowed_hosts="api.twiggy.test",
            mcp_allowed_origins="",
        )


def test_production_configuration_rejects_low_entropy_jwt_secret():
    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        Settings(
            environment="production",
            jwt_secret_key="a" * 48,
            database_url="postgresql+psycopg://user:strong-db-pass-123456@db:5432/app",
            cors_allowed_origins="",
            mcp_allowed_hosts="api.twiggy.test",
            mcp_allowed_origins="",
        )


def test_production_configuration_errors_do_not_print_secret_input():
    secret = "sentinel-secret-never-render-this"
    with pytest.raises(ValueError) as error:
        Settings(
            environment="production",
            jwt_secret_key=secret,
            database_url="postgresql+psycopg://user:strong-db-pass-123456@db:5432/app",
            cors_allowed_origins="*",
            mcp_allowed_hosts="api.twiggy.test",
            mcp_allowed_origins="",
        )
    assert secret not in str(error.value)


def test_production_startup_runs_database_validation(monkeypatch):
    from backend.app import main

    settings = Settings(
        environment="production",
        jwt_secret_key="safe-looking-long-secret-value-123456789",
        database_url="postgresql+psycopg://user:strong-db-pass-123456@db:5432/app",
        cors_allowed_origins="",
        mcp_allowed_hosts="api.twiggy.test",
        mcp_allowed_origins="",
    )
    checks = []
    monkeypatch.setattr(main, "settings", settings)
    monkeypatch.setattr(main, "validate_production_database", lambda: checks.append(True))
    monkeypatch.setattr(main, "dispose_engine", lambda: None)
    with TestClient(main.app) as client:
        assert client.get("/health/live").status_code == 200
    assert checks == [True]
