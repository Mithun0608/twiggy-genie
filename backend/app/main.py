import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
import logging
import os
import sys

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.exc import InterfaceError, OperationalError, TimeoutError as SQLAlchemyTimeoutError
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.middleware.base import RequestResponseEndpoint
from starlette.middleware.cors import CORSMiddleware
from starlette.routing import Mount

from backend.app.api.auth import router as auth_router
from backend.app.api.genie import router as genie_router
from backend.app.api.cart import router as cart_router
from backend.app.api.catalog import router as catalog_router
from backend.app.api.orders import router as orders_router
from backend.app.api.llm import router as llm_router
from backend.app.api.location import router as location_router
from backend.app.api.restaurant_discovery import router as restaurant_discovery_router
from backend.app.api.recommendations import router as recommendations_router
from backend.app.api.favorites import router as favorites_router
from backend.app.api.routes import router
from backend.app.core.config import get_settings
from backend.app.core.database import dispose_engine
from backend.app.core.deployment_checks import validate_production_database
from backend.app.core.observability import (
    RequestCorrelationMiddleware,
    configure_logging,
    current_request_id,
    log_event,
    metrics,
)
from backend.app.core.rate_limit import rate_limiter
from backend.app.core.request_size_limit import RequestSizeLimitMiddleware
from backend.app.mcp_server.auth import authenticate_mcp_request
from backend.app.mcp_server.server import mcp
from pathlib import Path

settings = get_settings()
mcp_transport_security = TransportSecuritySettings(
    allowed_hosts=[
        host.strip()
        for host in settings.mcp_allowed_hosts.split(",")
        if host.strip()
    ],
    allowed_origins=[
        origin.strip()
        for origin in settings.mcp_allowed_origins.split(",")
        if origin.strip()
    ],
)
def create_mcp_http_app() -> Starlette:
    return mcp.streamable_http_app(
        transport_security=mcp_transport_security
    )


mcp_mount = Mount("/", app=create_mcp_http_app())


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    configure_logging(settings.environment)
    mcp_mount.app = create_mcp_http_app()
    log_event(logging.getLogger("backend.lifecycle"), logging.INFO,
              "application_starting", component="lifecycle", environment=settings.environment)
    try:
        if settings.environment.casefold() in {"production", "prod"}:
            validate_production_database()
            log_event(logging.getLogger("backend.lifecycle"), logging.INFO,
                      "database_startup_check_passed", component="database")
        async with mcp.session_manager.run():
            log_event(logging.getLogger("backend.lifecycle"), logging.INFO,
                      "mcp_session_manager_started", component="mcp")
            warmup_task = None
            if (
                settings.semantic_embeddings_enabled
                and "pytest" not in sys.modules
                and "PYTEST_CURRENT_TEST" not in os.environ
            ):
                from backend.app.services.embeddings import warmup_embedding_model
                warmup_task = asyncio.create_task(asyncio.to_thread(warmup_embedding_model))
            yield
            if warmup_task is not None and not warmup_task.done():
                warmup_task.cancel()
    finally:
        log_event(logging.getLogger("backend.lifecycle"), logging.INFO,
                  "application_stopping", component="lifecycle", environment=settings.environment)
        dispose_engine()
        log_event(logging.getLogger("backend.lifecycle"), logging.INFO,
                  "database_engine_disposed", component="database")


app = FastAPI(
    title="Twiggy Genie Commerce API",
    version="0.1.0",
    lifespan=lifespan,
)


@app.exception_handler(OperationalError)
@app.exception_handler(InterfaceError)
@app.exception_handler(SQLAlchemyTimeoutError)
async def database_unavailable(_: Request, __: Exception) -> JSONResponse:
    category = "pool_timeout" if isinstance(__, SQLAlchemyTimeoutError) else "operational"
    metrics.record_database_failure(category)
    log_event(logging.getLogger("backend.database"), logging.WARNING,
              "database_request_failed", component="database", category=category)
    return JSONResponse(
        status_code=503,
        content={
            "detail": "Database temporarily unavailable. Please try again.",
            "request_id": current_request_id(),
        },
        headers={"Retry-After": "1"},
    )


@app.exception_handler(Exception)
async def unexpected_error(_: Request, __: Exception) -> JSONResponse:
    log_event(logging.getLogger("backend.api"), logging.ERROR,
              "request_failed_unexpectedly", component="api", category="other")
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error.", "request_id": current_request_id()},
    )

if settings.image_storage_backend.casefold() == "local":
    image_directory = Path(settings.image_storage_path).resolve()
    image_directory.mkdir(parents=True, exist_ok=True)
    app.mount("/static/food-images", StaticFiles(directory=str(image_directory)), name="food-images")


@app.get("/", include_in_schema=False)
async def api_home() -> RedirectResponse:
    """Send browser visits to the interactive API documentation."""
    return RedirectResponse(url="/docs")


@app.middleware("http")
async def authenticate_mcp(
    request: Request,
    call_next: RequestResponseEndpoint,
) -> Response:
    if request.url.path.rstrip("/") == "/mcp":
        try:
            rate_limiter.check(request, "mcp", settings.rate_limit_mcp_per_minute)
        except HTTPException as error:
            return Response(
                content=error.detail,
                status_code=error.status_code,
                headers=error.headers,
                media_type="text/plain",
            )
    return await authenticate_mcp_request(request, call_next)


app.add_middleware(
    RequestSizeLimitMiddleware,
    maximum_bytes=settings.max_request_body_bytes,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in settings.cors_allowed_origins.split(",")
        if origin.strip()
    ],
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "Last-Event-ID",
        "Mcp-Method",
        "Mcp-Name",
        "Mcp-Protocol-Version",
        "Mcp-Session-Id",
        "X-Request-ID",
    ],
    expose_headers=["Mcp-Session-Id", "X-Request-ID"],
)

app.add_middleware(RequestCorrelationMiddleware)

app.include_router(router)
app.include_router(auth_router)
app.include_router(genie_router)
app.include_router(cart_router)
app.include_router(orders_router)
app.include_router(llm_router)
app.include_router(location_router)
app.include_router(catalog_router)
app.include_router(restaurant_discovery_router)
app.include_router(recommendations_router)
app.include_router(favorites_router)
app.router.routes.append(mcp_mount)
