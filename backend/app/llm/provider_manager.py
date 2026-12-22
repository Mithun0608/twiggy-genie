from __future__ import annotations

import logging
import time
from typing import Any

from backend.app.core.config import Settings, get_settings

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
    try:
        if provider == "groq":
            from langchain_groq import ChatGroq
            return ChatGroq(model=model_name, api_key=settings.groq_api_key, temperature=0)
        if provider == "gemini":
            from langchain_google_genai import ChatGoogleGenerativeAI
            return ChatGoogleGenerativeAI(model=model_name, google_api_key=settings.gemini_api_key, temperature=0)
        if provider == "openrouter":
            from langchain_openai import ChatOpenAI
            return ChatOpenAI(model=model_name, api_key=settings.openrouter_api_key,
                              base_url=settings.openrouter_base_url, temperature=0)
        from langchain_ollama import ChatOllama
        return ChatOllama(model=model_name, base_url=settings.ollama_base_url, temperature=0)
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
            try:
                started = time.monotonic()
                model = create_chat_model(candidate, settings=settings).with_structured_output(schema)
                result = await model.ainvoke(messages)
                logger.info("llm_request provider=%s model=%s duration_ms=%d success=true",
                            candidate, provider_config(settings, candidate)["model"],
                            int((time.monotonic() - started) * 1000))
                return result, candidate, str(provider_config(settings, candidate)["model"])
            except Exception as error:
                safe_error = normalize_provider_error(error)
                errors.append(f"{candidate}: {safe_error}")
                logger.warning("llm_request provider=%s success=false error=%s", candidate, safe_error)
                if selected_mode == "manual":
                    break
        raise ProviderError("Genie is temporarily unavailable. " + " ".join(errors))


def normalize_provider_error(error: Exception) -> str:
    code = getattr(error, "status_code", None)
    text = str(error).casefold()
    if code == 401 or "unauthorized" in text or "invalid api key" in text:
        return "The provider rejected its server-side API key."
    if code == 429:
        return "The provider rate limit or quota was reached."
    if "timeout" in text or "timed out" in text:
        return "The provider request timed out."
    if "not found" in text or code == 404:
        return "The configured model is unavailable."
    if "connection" in text or "connecterror" in text:
        return "The provider could not be reached."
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
    await model.ainvoke("Return a clarification intent asking what food the user wants.")
    result = {"provider": provider, "model": model_name, "connected": True,
              "duration_ms": int((time.monotonic() - started) * 1000)}
    _health[provider] = {"connected": True, "status": "connected"}
    return result
