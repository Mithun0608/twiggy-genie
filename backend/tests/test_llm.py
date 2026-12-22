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
