from __future__ import annotations

import asyncio
import logging
import time

from backend.app.core.config import get_settings
from backend.app.core.observability import log_event, metrics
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
        log_event(logger, logging.INFO, "search_intent_succeeded", component="search",
                  provider=provider, operation="intent", outcome="success",
                  duration_ms=round((time.monotonic()-started)*1000, 2))
        return intent
    except asyncio.TimeoutError:
        duration_ms = settings.search_intent_timeout_seconds * 1000
        metrics.record_llm(settings.llm_provider, "intent", "timeout", "timeout", duration_ms)
        log_event(logger, logging.WARNING, "search_intent_timed_out", component="search",
                  provider=settings.llm_provider, operation="intent", outcome="timeout",
                  category="timeout", duration_ms=round(duration_ms, 2))
        log_event(logger, logging.INFO, "search_intent_deterministic_fallback", component="search",
                  operation="intent", category="timeout", outcome="success")
        return None
    except (ProviderError, ValueError, TypeError) as error:
        category = "invalid_response" if isinstance(error, (ValueError, TypeError)) else "unavailable"
        log_event(logger, logging.INFO, "search_intent_deterministic_fallback", component="search",
                  operation="intent", category=category, outcome="success")
        return None
    except Exception as error:
        # Provider adapters can surface validation and transport exceptions from several libraries.
        log_event(logger, logging.INFO, "search_intent_deterministic_fallback", component="search",
                  operation="intent", category="other", outcome="success")
        return None

