from fastapi import APIRouter, Depends
import logging
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError, TimeoutError as SQLAlchemyTimeoutError
from starlette.responses import JSONResponse

from backend.app.core import database
from backend.app.core.database import get_engine, get_session_factory
from backend.app.core.observability import current_request_id, log_event, metrics
from backend.app.llm.provider_manager import available_providers
from backend.app.api.auth import get_current_user
from backend.app.models import User

router = APIRouter()
_ORIGINAL_SESSION_FACTORY = get_session_factory


@router.get("/health", tags=["health"])
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/live", tags=["health"])
def liveness() -> dict[str, str]:
    return {"status": "ok"}


def database_is_available() -> bool:
    try:
        factory_fn = (
            get_session_factory
            if get_session_factory is not _ORIGINAL_SESSION_FACTORY
            else database.get_session_factory
        )
        with factory_fn()() as session:
            session.execute(text("SELECT 1"))
        return True
    except (SQLAlchemyError, SQLAlchemyTimeoutError) as error:
        category = "pool_timeout" if isinstance(error, SQLAlchemyTimeoutError) else "operational"
        metrics.record_database_failure(category)
        log_event(logging.getLogger("backend.database"), logging.WARNING,
                  "database_health_check_failed", component="database", category=category)
        return False


def database_pool_status() -> dict[str, int] | None:
    try:
        pool = database.get_engine().pool
        status = {}
        for key, method_name in (("size", "size"), ("checked_out", "checkedout"),
                                 ("checked_in", "checkedin"), ("overflow", "overflow")):
            method = getattr(pool, method_name, None)
            if callable(method):
                status[key] = int(method())
        return status or None
    except Exception:
        return None


@router.get("/health/ready", tags=["health"])
def readiness() -> JSONResponse:
    available = database_is_available()
    return JSONResponse(
        status_code=200 if available else 503,
        content={
            "status": "ready" if available else "not_ready",
            "dependencies": {"database": "available" if available else "unavailable"},
            "request_id": current_request_id(),
        },
    )


@router.get("/health/dependencies", tags=["health"])
def dependency_status() -> dict[str, object]:
    database_available = database_is_available()
    providers = available_providers()
    return {
        "database": "available" if database_available else "unavailable",
        "database_pool": database_pool_status(),
        "llm_providers": [
            {
                "provider": item["provider"],
                "configured": item["configured"],
                "status": item["status"],
            }
            for item in providers
        ],
    }


@router.get("/api/metrics", tags=["observability"])
def metrics_view(_: User = Depends(get_current_user)) -> dict[str, object]:
    """Expose bounded aggregate metrics only to authenticated users."""
    return metrics.snapshot()
