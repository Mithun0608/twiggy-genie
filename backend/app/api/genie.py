from functools import lru_cache
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status

from backend.agent.graph.genie import build_genie_graph
from backend.agent.graph.schemas import GenieChatRequest, GenieChatResponse
from backend.app.api.auth import get_current_user
from backend.app.core.config import get_settings
from backend.app.core.rate_limit import rate_limiter
from backend.app.models import User

router = APIRouter(prefix="/api/genie", tags=["genie"])


@lru_cache
def get_genie_graph():
    return build_genie_graph()


@router.post("/chat", response_model=GenieChatResponse)
async def chat(
    body: GenieChatRequest,
    request: Request,
    user: User = Depends(get_current_user),
) -> GenieChatResponse:
    rate_limiter.check(request, "mcp", get_settings().rate_limit_mcp_per_minute)
    authorization = request.headers.get("authorization", "")
    scheme, separator, token = authorization.partition(" ")
    if not separator or scheme.casefold() != "bearer" or not token.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="A Bearer token is required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    profile = user.profile
    if profile is None:
        raise HTTPException(status_code=409, detail="Your user profile is incomplete")
    settings = get_settings()
    try:
        result = await get_genie_graph().ainvoke(
            {
                "message": body.message,
                "profile": {
                    "diet": profile.diet,
                    "allergens": list(profile.allergens or []),
                    "default_food_budget": str(profile.default_food_budget),
                    "city": profile.default_city,
                    "addresses": list(profile.saved_addresses or []),
                    "location_latitude": profile.current_latitude,
                    "location_longitude": profile.current_longitude,
                    "location_city": profile.location_city,
                    "llm_mode": profile.llm_mode or settings.llm_mode,
                    "llm_provider": profile.llm_provider or settings.llm_provider,
                },
            },
            config={
                "configurable": {
                    "thread_id": f"{user.id}:{body.conversation_id}",
                    "auth_token": token.strip(),
                    "api_url": settings.genie_api_url,
                    "mcp_url": settings.mcp_server_url,
                }
            },
        )
    except Exception as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Genie could not complete this turn. Please try again.",
        ) from error
    confirmation_id = result.get("confirmation_id")
    order_id = result.get("order_id")
    return GenieChatResponse(
        conversation_id=body.conversation_id,
        message=result.get("response") or "I couldn't complete that request.",
        awaiting_approval=bool(result.get("awaiting_approval")),
        confirmation_id=UUID(str(confirmation_id)) if confirmation_id else None,
        order_id=UUID(str(order_id)) if order_id else None,
        preview=result.get("preview"),
        trace=result.get("trace", []),
        llm_provider=result.get("llm_provider"),
        llm_model=result.get("llm_model"),
    )
