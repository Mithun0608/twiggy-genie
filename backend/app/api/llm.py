from __future__ import annotations

import time
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.app.api.auth import get_current_user
from backend.app.core.config import get_settings
from backend.app.core.database import get_db
from backend.app.llm.provider_manager import (
    PROVIDERS, ProviderError, available_providers, mark_provider_failed,
    normalize_provider_error, provider_config, test_provider,
)
from backend.app.models import User

router = APIRouter(prefix="/api/llm", tags=["llm"])
_last_test: dict[tuple[UUID, str], float] = {}


class LLMSelection(BaseModel):
    mode: Literal["auto", "manual"]
    provider: str


def _effective(user: User) -> tuple[str, str]:
    settings = get_settings()
    return (user.profile.llm_mode or settings.llm_mode,
            user.profile.llm_provider or settings.llm_provider)


@router.get("/providers")
def providers(_: User = Depends(get_current_user)) -> dict:
    return {"providers": available_providers()}


@router.get("/status")
def status_view(_: User = Depends(get_current_user)) -> dict:
    return {"providers": available_providers()}


@router.get("/config")
def read_config(user: User = Depends(get_current_user)) -> dict:
    mode, provider = _effective(user)
    item = provider_config(get_settings(), provider)
    return {"mode": mode, "provider": provider, "model": item["model"]}


@router.put("/config")
def update_config(selection: LLMSelection, user: User = Depends(get_current_user),
                  session: Session = Depends(get_db)) -> dict:
    if selection.provider not in PROVIDERS:
        raise HTTPException(status_code=422, detail="Unsupported provider.")
    if not provider_config(get_settings(), selection.provider)["configured"]:
        raise HTTPException(status_code=422, detail="That provider is not configured on this server.")
    provider_state = next(item for item in available_providers() if item["provider"] == selection.provider)
    if not provider_state["tool_calling"]:
        raise HTTPException(status_code=422, detail="Test this provider successfully before selecting it.")
    if user.profile is None:
        raise HTTPException(status_code=409, detail="Your user profile is incomplete.")
    user.profile.llm_mode = selection.mode
    user.profile.llm_provider = selection.provider
    session.commit()
    return read_config(user)


@router.post("/providers/{provider}/test")
async def test(provider: str, user: User = Depends(get_current_user)) -> dict:
    now = time.monotonic()
    key = (user.id, provider)
    if now - _last_test.get(key, 0) < 30:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                            detail="Wait 30 seconds before testing this provider again.")
    _last_test[key] = now
    try:
        return await test_provider(provider)
    except Exception as error:
        # Provider error messages are normalized and never include credentials.
        mark_provider_failed(provider)
        message = str(error) if isinstance(error, ProviderError) else normalize_provider_error(error)
        raise HTTPException(status_code=503, detail=message) from None
