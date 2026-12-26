import asyncio
from types import SimpleNamespace

import pytest

from backend.app.core.config import Settings
from backend.app.llm import provider_manager


class FakeStructuredModel:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error

    def with_structured_output(self, _schema):
        return self

    async def ainvoke(self, _messages):
        if self.error:
            raise self.error
        return self.result


def test_auto_mode_falls_back_in_configured_order(monkeypatch):
    settings = Settings(llm_mode="auto", llm_provider="groq",
                        llm_fallback_order="gemini,openrouter,ollama",
                        groq_api_key="g-key", groq_model="g-model",
                        gemini_api_key="gm-key", gemini_model="gm-model")
    attempted = []

    def fake_create(provider, *, settings):
        attempted.append(provider)
        if provider == "groq":
            return FakeStructuredModel(error=RuntimeError("unavailable"))
        return FakeStructuredModel(result=SimpleNamespace(action="clarify"))

    monkeypatch.setattr(provider_manager, "create_chat_model", fake_create)
    result, provider, model = asyncio.run(provider_manager.ProviderManager(settings).parse_intent(dict, [("human", "help")]))
    assert result.action == "clarify"
    assert (provider, model) == ("gemini", "gm-model")
    assert attempted == ["groq", "gemini"]


def test_manual_mode_does_not_fallback(monkeypatch):
    settings = Settings(llm_mode="manual", llm_provider="groq",
                        llm_fallback_order="gemini", groq_api_key="g-key",
                        groq_model="g-model", gemini_api_key="gm-key", gemini_model="gm-model")
    attempted = []

    def fake_create(provider, *, settings):
        attempted.append(provider)
        return FakeStructuredModel(error=RuntimeError("temporary failure"))

    monkeypatch.setattr(provider_manager, "create_chat_model", fake_create)
    with pytest.raises(provider_manager.ProviderError):
        asyncio.run(provider_manager.ProviderManager(settings).parse_intent(
            dict, [("human", "help")], mode="manual", provider="groq"
        ))
    assert attempted == ["groq"]


def test_unconfigured_provider_has_no_model():
    settings = Settings(_env_file=None)
    assert provider_manager.provider_config(settings, "ollama") == {
        "configured": False, "model": None
    }


def test_error_normalization_does_not_return_provider_payload():
    error = RuntimeError("provider exposed internal authentication token")
    assert provider_manager.normalize_provider_error(error) == "The provider request failed."


def test_http_sdk_read_timeout_is_classified_and_retried():
    class ReadTimeout(Exception):
        pass

    error = ReadTimeout()
    assert provider_manager.provider_error_category(error) == "timeout"
    assert provider_manager._is_transient_provider_error(error) is True
    assert provider_manager.normalize_provider_error(error) == "The provider request timed out."


def test_model_not_found_is_not_transient_and_is_normalized():
    class ProviderNotFound(Exception):
        status_code = 404

    error = ProviderNotFound()
    assert provider_manager.provider_error_category(error) == "not_found"
    assert provider_manager._is_transient_provider_error(error) is False
    assert provider_manager.normalize_provider_error(error) == "The configured model is unavailable."


def test_provider_test_rejects_malformed_structured_result(monkeypatch):
    settings = Settings(
        _env_file=None,
        groq_api_key="test-key",
        groq_model="test-model",
        llm_request_timeout_seconds=0.1,
    )
    monkeypatch.setattr(
        provider_manager,
        "create_chat_model",
        lambda _provider, *, settings: FakeStructuredModel(result={"unexpected": "shape"}),
    )
    with pytest.raises(ValueError):
        asyncio.run(provider_manager.test_provider("groq", settings))


def test_groq_tool_use_failed_400_recovers_via_json_mode_or_raw():
    class GroqLikeModel:
        def __init__(self):
            self.methods = []

        def with_structured_output(self, schema, *, method="function_calling"):
            self.methods.append(method)
            outer = self

            class Runnable:
                async def ainvoke(self, _messages):
                    if method == "function_calling":
                        err = RuntimeError("tool_use_failed")
                        err.status_code = 400
                        raise err
                    return {"dish": "biryani", "needs_location": False}

            return Runnable()

        async def ainvoke(self, _messages):
            return '{"dish":"biryani"}'

    from backend.app.schemas.search_intent import SearchIntent

    model = GroqLikeModel()
    result = asyncio.run(
        provider_manager._invoke_structured(
            model, "groq", SearchIntent, [("human", "biryani")], 2.0
        )
    )
    assert isinstance(result, SearchIntent)
    assert result.dish == "biryani"
    assert model.methods[0] == "json_mode"


def test_gemini_schema_strips_additional_properties():
    from backend.app.schemas.search_intent import SearchIntent

    stripped = provider_manager._schema_json(SearchIntent)
    assert stripped is not None
    assert "additionalProperties" not in stripped
