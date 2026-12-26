from __future__ import annotations

import asyncio
import inspect
import json
import logging
import random
import re
import time
from typing import Any

from backend.app.core.config import Settings, get_settings
from backend.app.core.observability import log_event, metrics

logger = logging.getLogger(__name__)
PROVIDERS = ("groq", "gemini", "openrouter", "ollama")
_health: dict[str, dict[str, Any]] = {}


class ProviderError(RuntimeError):
    """Safe, user-facing provider configuration or availability error."""


def _strip_additional_properties(node: Any) -> Any:
    """Recursively remove additionalProperties for providers whose schema validators reject it."""
    if isinstance(node, dict):
        return {
            key: _strip_additional_properties(value)
            for key, value in node.items()
            if key != "additionalProperties"
        }
    if isinstance(node, list):
        return [_strip_additional_properties(item) for item in node]
    return node


def _schema_json(schema: Any) -> dict[str, Any] | None:
    model_json_schema = getattr(schema, "model_json_schema", None)
    if callable(model_json_schema):
        return _strip_additional_properties(model_json_schema())
    return None


def _augment_messages_for_json(
    messages: Any,
    schema: Any,
) -> Any:
    """Append compact JSON-output instructions when invoking json_mode or raw JSON completion."""
    schema_dict = _schema_json(schema)
    instruction = "Respond ONLY with a single valid JSON object. Do not include markdown fences or prose."
    if schema_dict is not None:
        instruction = (
            "Respond ONLY with a single valid JSON object matching this JSON schema "
            "(omit null/unset optional fields or set them to null; no markdown fences or extra text):\n"
            + json.dumps(schema_dict, separators=(",", ":"))
        )
    if isinstance(messages, str):
        return [("system", instruction), ("human", messages)]
    if isinstance(messages, list):
        updated = list(messages)
        if updated and isinstance(updated[0], tuple) and updated[0][0] == "system":
            updated[0] = ("system", f"{updated[0][1]}\n\n{instruction}")
        else:
            updated.insert(0, ("system", instruction))
        return updated
    return messages


def _extract_json_object(raw: Any, schema: Any) -> Any:
    if hasattr(schema, "model_validate") and isinstance(raw, schema):
        return raw
    if isinstance(raw, dict):
        return schema.model_validate(raw) if hasattr(schema, "model_validate") else raw
    content = getattr(raw, "content", raw)
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") if isinstance(part, dict) else str(part)
            for part in content
        )
    if not isinstance(content, str):
        raise ValueError("Provider returned non-text content")
    cleaned = content.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
    if fence:
        cleaned = fence.group(1)
    else:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            cleaned = cleaned[start : end + 1]
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("Provider JSON output must be an object")
    return schema.model_validate(parsed) if hasattr(schema, "model_validate") else parsed


def _supports_method_kwarg(structured_fn: Any) -> bool:
    try:
        sig = inspect.signature(structured_fn)
    except (TypeError, ValueError):
        return False
    return "method" in sig.parameters or any(
        p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
    )


def _preferred_methods(provider: str) -> tuple[str, ...]:
    # Groq gpt-oss-20b intermittently fails forced function_calling with HTTP 400 tool_use_failed;
    # json_mode is faster and avoids tool_choice failures. Gemini works cleanly with json_schema.
    if provider == "groq":
        return ("json_mode", "json_schema", "raw_json")
    if provider == "gemini":
        return ("json_schema", "json_mode", "raw_json")
    if provider == "openrouter":
        return ("json_mode", "raw_json")
    if provider == "ollama":
        return ("json_schema", "json_mode", "raw_json")
    return ("json_mode", "raw_json")


def _is_schema_or_format_rejection(error: Exception) -> bool:
    code = _status_code(error)
    if code == 400:
        return True
    text = str(error).casefold()
    return any(
        marker in text
        for marker in ("response_format", "json_schema", "json_mode", "tool_use_failed", "tool choice")
    )


async def _invoke_structured(
    model: Any,
    provider: str,
    schema: Any,
    messages: Any,
    timeout: float,
) -> Any:
    structured_fn = getattr(model, "with_structured_output", None)
    if not callable(structured_fn):
        raise ProviderError("Model does not support structured output.")

    # Preserve compatibility with unit-test fakes whose with_structured_output takes only (schema).
    if not _supports_method_kwarg(structured_fn):
        runnable = structured_fn(schema)
        result = await asyncio.wait_for(runnable.ainvoke(messages), timeout=timeout)
        if hasattr(schema, "model_validate"):
            result = schema.model_validate(result)
        return result

    schema_input: Any = schema
    if provider == "gemini":
        stripped = _schema_json(schema)
        if stripped is not None:
            schema_input = stripped

    last_error: Exception | None = None
    for method in _preferred_methods(provider):
        try:
            if method == "raw_json":
                payload = _augment_messages_for_json(messages, schema)
                raw = await asyncio.wait_for(model.ainvoke(payload), timeout=timeout)
                return _extract_json_object(raw, schema)
            if method == "json_mode":
                runnable = structured_fn(schema, method="json_mode")
                payload = _augment_messages_for_json(messages, schema)
                result = await asyncio.wait_for(runnable.ainvoke(payload), timeout=timeout)
            else:
                runnable = structured_fn(schema_input, method=method)
                result = await asyncio.wait_for(runnable.ainvoke(messages), timeout=timeout)
                if result is None and schema_input is not schema:
                    runnable = structured_fn(schema, method=method)
                    result = await asyncio.wait_for(runnable.ainvoke(messages), timeout=timeout)
            if hasattr(schema, "model_validate"):
                result = schema.model_validate(result)
            return result
        except Exception as error:
            last_error = error
            if _is_schema_or_format_rejection(error) or (
                method != "raw_json" and "validation" in type(error).__name__.casefold()
            ):
                continue
            raise
    assert last_error is not None
    raise last_error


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
                           mode: str | None = None, provider: str | None = None,
                           total_timeout_seconds: float | None = None) -> tuple[Any, str, str]:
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
        deadline = (
            time.monotonic() + total_timeout_seconds
            if total_timeout_seconds is not None and total_timeout_seconds > 0
            else None
        )
        for candidate in order:
            if deadline is not None and time.monotonic() >= deadline:
                errors.append(f"{candidate}: Skipped after overall LLM timeout budget.")
                break
            last_error: Exception | None = None
            for attempt in range(settings.llm_max_retries + 1):
                remaining = (
                    max(0.1, deadline - time.monotonic())
                    if deadline is not None
                    else settings.llm_request_timeout_seconds
                )
                attempt_timeout = min(settings.llm_request_timeout_seconds, remaining)
                attempt_started = time.monotonic()
                try:
                    chat_model = create_chat_model(candidate, settings=settings)
                    result = await _invoke_structured(
                        chat_model, candidate, schema, messages, attempt_timeout
                    )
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
                    if deadline is not None and time.monotonic() >= deadline:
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

    chat_model = create_chat_model(provider, settings=settings)
    # This real structured response checks connectivity and schema/tool support.
    try:
        result = await _invoke_structured(
            chat_model,
            provider,
            GenieIntent,
            [
                ("system", "Extract a structured GenieIntent JSON object."),
                ("human", "Return action='clarify' asking what food the user wants."),
            ],
            settings.llm_request_timeout_seconds,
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
