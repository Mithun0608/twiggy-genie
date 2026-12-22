from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.staticfiles import StaticFiles
from fastapi.responses import RedirectResponse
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
    mcp_mount.app = create_mcp_http_app()
    async with mcp.session_manager.run():
        yield


app = FastAPI(
    title="Twiggy Genie Commerce API",
    version="0.1.0",
    lifespan=lifespan,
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
    return await authenticate_mcp_request(request, call_next)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in settings.mcp_allowed_origins.split(",")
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
    ],
    expose_headers=["Mcp-Session-Id"],
)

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
