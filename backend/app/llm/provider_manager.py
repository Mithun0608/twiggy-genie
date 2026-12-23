from __future__ import annotations

import logging
import asyncio
import random
import time
from typing import Any

from backend.app.core.config import Settings, get_settings
from backend.app.core.observability import log_event, metrics

logger = logging.getLogger(__name__)
PROVIDERS = ("groq", "gemini", "openrouter", "ollama")
_health: dict[str, dict[str, Any]] = {}


class ProviderError(RuntimeError):
    """Safe, user-facing provider configuration or availability error."""


def provider_config(settings: Settings, provider: str) -> dict[str, Any]:
    if provider not in PROVIDERS:
        raise ProviderError("Unsupported LLM provider.")
    values = {
        "groq": (settings.groq_api_key, settings.groq_model),
        "gemini": (settings.gemini_api_key, settings.gemini_model),
        "openrouter": (settings.openrouter_api_key, settings.openrouter_model),
        "ollama": (True, settings.ollama_model),
    }
    credential, model_name = values[provider]
    return {"configured": bool(credential and model_name), "model": model_name}


def create_chat_model(provider: str, *, settings: Settings | None = None) -> Any:
    settings = settings or get_settings()
    config = provider_config(settings, provider)
    if not config["configured"]:
        raise ProviderError(f"{provider.title()} is not configured with credentials and a model.")
    model_name = config["model"]
    timeout = settings.llm_request_timeout_seconds
    try:
        if provider == "groq":
            from langchain_groq import ChatGroq
            return ChatGroq(model=model_name, api_key=settings.groq_api_key,
                            temperature=0, timeout=timeout, max_retries=0)
        if provider == "gemini":
            from langchain_google_genai import ChatGoogleGenerativeAI
            return ChatGoogleGenerativeAI(model=model_name, google_api_key=settings.gemini_api_key,
                                          temperature=0, request_timeout=timeout, retries=0)
        if provider == "openrouter":
            from langchain_openai import ChatOpenAI
            return ChatOpenAI(model=model_name, api_key=settings.openrouter_api_key,
                              base_url=settings.openrouter_base_url, temperature=0,
                              timeout=timeout, max_retries=0)
        from langchain_ollama import ChatOllama
        return ChatOllama(model=model_name, base_url=settings.ollama_base_url,
                          temperature=0,
                          client_kwargs={"timeout": timeout},
                          async_client_kwargs={"timeout": timeout})
    except ImportError as error:
        raise ProviderError(f"The {provider.title()} integration package is not installed.") from error


def available_providers(settings: Settings | None = None) -> list[dict[str, Any]]:
    settings = settings or get_settings()
    result = []
    for name in PROVIDERS:
        item = provider_config(settings, name)
        health = _health.get(name, {})
        result.append({"provider": name, "model": item["model"],
                       "configured": item["configured"], "tool_calling": health.get("connected", False),
                       "status": health.get("status", "not_configured" if not item["configured"] else "not_tested")})
    return result


class ProviderManager:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()

    async def parse_intent(self, schema: Any, messages: list[tuple[str, str]], *,
                           mode: str | None = None, provider: str | None = None) -> tuple[Any, str, str]:
        settings = self.settings
        selected_mode = mode or settings.llm_mode
        primary = provider or settings.llm_provider
        if selected_mode not in {"auto", "manual"}:
            raise ProviderError("LLM mode must be auto or manual.")
        if primary not in PROVIDERS:
            raise ProviderError("Unsupported LLM provider.")
        order = [primary]
        if selected_mode == "auto":
            order.extend(name.strip() for name in settings.llm_fallback_order.split(",")
                         if name.strip() in PROVIDERS and name.strip() != primary)
        errors: list[str] = []
        for candidate in order:
            started = time.monotonic()
            last_error: Exception | None = None
            for attempt in range(settings.llm_max_retries + 1):
                attempt_started = time.monotonic()
                try:
                    model = create_chat_model(candidate, settings=settings).with_structured_output(schema)
                    result = await asyncio.wait_for(
                        model.ainvoke(messages), timeout=settings.llm_request_timeout_seconds
                    )
                    if hasattr(schema, "model_validate"):
                        result = schema.model_validate(result)
                    _health[candidate] = {"connected": True, "status": "connected"}
                    duration_ms = (time.monotonic() - attempt_started) * 1000
                    metrics.record_llm(candidate, "intent", "success", "success", duration_ms)
                    log_event(logger, logging.INFO, "llm_request_complete", component="llm",
                              provider=candidate, operation="intent", outcome="success",
                              duration_ms=round(duration_ms, 2))
                    return result, candidate, str(provider_config(settings, candidate)["model"])
                except Exception as error:
                    last_error = error
                    category = provider_error_category(error)
                    duration_ms = (time.monotonic() - attempt_started) * 1000
                    outcome = "timeout" if category == "timeout" else "failure"
                    metrics.record_llm(candidate, "intent", outcome, category, duration_ms)
                    if not _is_transient_provider_error(error) or attempt >= settings.llm_max_retries:
                        break
                    cap = min(
                        settings.llm_retry_max_seconds,
                        settings.llm_retry_base_seconds * (2 ** attempt),
                    )
                    metrics.record_llm_retry(candidate, category)
                    log_event(logger, logging.WARNING, "llm_provider_retry", component="llm",
                              provider=candidate, operation="intent", category=category,
                              retry=True, attempt=attempt + 1)
                    if cap:
                        await asyncio.sleep(random.uniform(cap / 2, cap))
            assert last_error is not None
            safe_error = normalize_provider_error(last_error)
            errors.append(f"{candidate}: {safe_error}")
            mark_provider_failed(candidate)
            log_event(logger, logging.WARNING, "llm_provider_failed", component="llm",
                      provider=candidate, operation="intent", outcome="failure",
                      category=provider_error_category(last_error))
            if selected_mode == "manual":
                break
            next_index = order.index(candidate) + 1
            if next_index < len(order):
                fallback_provider = order[next_index]
                metrics.record_llm_fallback(candidate, fallback_provider)
                log_event(logger, logging.INFO, "llm_provider_fallback", component="llm",
                          provider=candidate, fallback_provider=fallback_provider,
                          operation="intent", outcome="success")
        raise ProviderError("Genie is temporarily unavailable. " + " ".join(errors))


def _status_code(error: Exception) -> int | None:
    status = getattr(error, "status_code", None)
    if status is None:
        status = getattr(getattr(error, "response", None), "status_code", None)
    return status if isinstance(status, int) else None


def _is_transient_provider_error(error: Exception) -> bool:
    code = _status_code(error)
    if code is not None:
        return code == 429 or code >= 500
    error_type = type(error).__name__.casefold()
    if (
        isinstance(error, (TimeoutError, ConnectionError, OSError))
        or "timeout" in error_type
        or "connection" in error_type
        or "connecterror" in error_type
    ):
        return True
    text = str(error).casefold()
    return any(term in text for term in ("timeout", "timed out", "connection", "temporarily unavailable"))


def provider_error_category(error: Exception) -> str:
    code = _status_code(error)
    text = str(error).casefold()
    error_type = type(error).__name__.casefold()
    if code in {401, 403} or "unauthorized" in text or "invalid api key" in text:
        return "authentication"
    if code == 429:
        return "rate_limit"
    if code == 404:
        return "not_found"
    if (
        isinstance(error, TimeoutError)
        or "timeout" in error_type
        or "timed out" in error_type
        or "timeout" in text
        or "timed out" in text
    ):
        return "timeout"
    if (
        (code is not None and code >= 500)
        or "connection" in error_type
        or "connecterror" in error_type
        or "connection" in text
        or "connecterror" in text
    ):
        return "unavailable"
    if "validation" in error_type:
        return "invalid_response"
    if isinstance(error, ProviderError):
        return "configuration"
    return "other"


def normalize_provider_error(error: Exception) -> str:
    code = _status_code(error)
    text = str(error).casefold()
    error_type = type(error).__name__.casefold()
    if code in {401, 403} or "unauthorized" in text or "invalid api key" in text:
        return "The provider rejected its server-side API key."
    if code == 429:
        return "The provider rate limit or quota was reached."
    if "timeout" in error_type or "timed out" in error_type or "timeout" in text or "timed out" in text:
        return "The provider request timed out."
    if "not found" in error_type or "not found" in text or code == 404:
        return "The configured model is unavailable."
    if code is not None and code >= 500:
        return "The provider is temporarily unavailable."
    if "connection" in error_type or "connecterror" in error_type or "connection" in text or "connecterror" in text:
        return "The provider could not be reached."
    if "validation" in type(error).__name__.casefold():
        return "The provider returned an invalid structured response."
    return "The provider request failed."


def mark_provider_failed(provider: str) -> None:
    if provider in PROVIDERS:
        _health[provider] = {"connected": False, "status": "unavailable"}


async def test_provider(provider: str, settings: Settings | None = None) -> dict[str, Any]:
    settings = settings or get_settings()
    model_name = provider_config(settings, provider)["model"]
    started = time.monotonic()
    from backend.agent.graph.schemas import GenieIntent

    model = create_chat_model(provider, settings=settings).with_structured_output(GenieIntent)
    # This real structured response checks connectivity and schema/tool support.
    try:
        result = await asyncio.wait_for(
            model.ainvoke("Return a clarification intent asking what food the user wants."),
            timeout=settings.llm_request_timeout_seconds,
        )
        GenieIntent.model_validate(result)
    except Exception as error:
        duration_ms = (time.monotonic() - started) * 1000
        category = provider_error_category(error)
        metrics.record_llm(provider, "provider_test", "timeout" if category == "timeout" else "failure", category, duration_ms)
        log_event(logger, logging.WARNING, "llm_provider_test_failed", component="llm",
                  provider=provider, operation="provider_test", outcome="failure", category=category,
                  duration_ms=round(duration_ms, 2))
        raise
    result = {"provider": provider, "model": model_name, "connected": True,
              "duration_ms": int((time.monotonic() - started) * 1000)}
    metrics.record_llm(provider, "provider_test", "success", "success", result["duration_ms"])
    log_event(logger, logging.INFO, "llm_provider_test_succeeded", component="llm",
              provider=provider, operation="provider_test", outcome="success",
              duration_ms=result["duration_ms"])
    _health[provider] = {"connected": True, "status": "connected"}
    return result
