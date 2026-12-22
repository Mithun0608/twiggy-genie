from __future__ import annotations

import asyncio
import logging
import time

from backend.app.core.config import get_settings
from backend.app.llm.provider_manager import ProviderError, ProviderManager
from backend.app.schemas.search_intent import SearchIntent

logger = logging.getLogger(__name__)
_TIMEOUT_SECONDS = None


async def extract_search_intent(query: str, *, manager: ProviderManager | None = None, request_id: str | None = None) -> SearchIntent | None:
    """Return validated intent, or None so callers can use deterministic parsing."""
    settings = get_settings()
    manager = manager or ProviderManager(settings)
    prompt = (
        "Extract food search intent from this user query. Return only fields supported by the text. "
        "Do not invent menu items, prices, availability, restaurants, ratings, or locations. "
        "For requests like 'near me', set needs_location true. User query: " + query
    )
    started = time.monotonic()
    try:
        result, provider, model = await asyncio.wait_for(
            manager.parse_intent(SearchIntent, [("human", prompt)]),
            timeout=settings.search_intent_timeout_seconds,
        )
        intent = SearchIntent.from_result(result)
        logger.info("search_intent request_id=%s method=llm_extraction provider=%s model=%s duration_ms=%.2f", request_id or "unassigned", provider, model, (time.monotonic()-started)*1000)
        return intent
    except asyncio.TimeoutError:
        logger.info("search_intent request_id=%s method=extraction_timeout reason=provider_timeout duration_ms=%.2f", request_id or "unassigned", settings.search_intent_timeout_seconds*1000)
        logger.info("search_intent request_id=%s method=deterministic_fallback reason=timeout", request_id or "unassigned")
        return None
    except (ProviderError, ValueError, TypeError) as error:
        logger.info("search_intent request_id=%s method=extraction_failure reason=%s", request_id or "unassigned", type(error).__name__)
        logger.info("search_intent request_id=%s method=deterministic_fallback reason=%s", request_id or "unassigned", type(error).__name__)
        return None
    except Exception as error:
        # Provider adapters can surface validation and transport exceptions from several libraries.
        logger.info("search_intent request_id=%s method=extraction_failure reason=%s", request_id or "unassigned", type(error).__name__)
        logger.info("search_intent request_id=%s method=deterministic_fallback reason=%s", request_id or "unassigned", type(error).__name__)
        return None

