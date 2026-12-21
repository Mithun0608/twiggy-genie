from contextvars import ContextVar, Token
from uuid import UUID

from fastapi import HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session, sessionmaker
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import JSONResponse, Response

from backend.app.api.auth import get_current_user
from backend.app.core.database import get_session_factory
from backend.app.models import User

_authenticated_user_id: ContextVar[UUID | None] = ContextVar(
    "authenticated_mcp_user_id",
    default=None,
)


def get_mcp_session_factory() -> sessionmaker[Session]:
    return get_session_factory()


def require_mcp_user(session: Session) -> User:
    user_id = _authenticated_user_id.get()
    if user_id is None:
        raise HTTPException(status_code=401, detail="MCP authentication is required")
    user = session.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="MCP authentication is no longer valid")
    return user


async def authenticate_mcp_request(
    request: Request,
    call_next: RequestResponseEndpoint,
) -> Response:
    if request.url.path.rstrip("/") != "/mcp":
        return await call_next(request)

    authorization = request.headers.get("authorization", "")
    scheme, separator, token = authorization.partition(" ")
    if not separator or scheme.casefold() != "bearer" or not token.strip():
        return JSONResponse(
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
            content={
                "error": {
                    "code": "UNAUTHENTICATED",
                    "message": "A valid Bearer token is required",
                }
            },
        )

    credentials = HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials=token.strip(),
    )
    try:
        with get_mcp_session_factory()() as session:
            user = get_current_user(credentials=credentials, session=session)
            user_id = user.id
    except HTTPException:
        return JSONResponse(
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
            content={
                "error": {
                    "code": "UNAUTHENTICATED",
                    "message": "Bearer token is invalid or expired",
                }
            },
        )

    context_token: Token[UUID | None] = _authenticated_user_id.set(user_id)
    request.state.mcp_user_id = user_id
    try:
        return await call_next(request)
    finally:
        _authenticated_user_id.reset(context_token)
