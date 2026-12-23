from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from backend.app.core.config import Settings, get_settings


@lru_cache
def get_engine() -> Engine:
    return create_database_engine(get_settings())


def create_database_engine(settings: Settings) -> Engine:
    options: dict[str, object] = {
        "pool_pre_ping": True,
        "pool_size": settings.database_pool_size,
        "max_overflow": settings.database_max_overflow,
        "pool_timeout": settings.database_pool_timeout_seconds,
        "pool_recycle": settings.database_pool_recycle_seconds,
    }
    if settings.database_url.startswith(("postgresql://", "postgresql+")):
        options["connect_args"] = {
            "connect_timeout": settings.database_connect_timeout_seconds,
        }
    return create_engine(settings.database_url, **options)


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    with get_session_factory()() as session:
        try:
            yield session
        except Exception:
            try:
                session.rollback()
            except SQLAlchemyError:
                pass
            raise


def dispose_engine() -> None:
    if get_engine.cache_info().currsize:
        get_engine().dispose()
