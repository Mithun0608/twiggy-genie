import asyncio
import json
import logging

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.responses import JSONResponse

from backend.app.core.observability import (
    InternalMetrics,
    JsonLogFormatter,
    RequestCorrelationMiddleware,
    log_event,
    metrics,
)
from backend.app.main import app


@pytest.fixture(autouse=True)
def reset_metrics():
    metrics.reset()
    yield
    metrics.reset()


def test_request_id_is_generated_and_valid_incoming_id_is_preserved():
    with TestClient(app) as client:
        generated = client.get("/health/live")
        supplied = client.get("/health/live", headers={"X-Request-ID": "client-request_42"})
    assert generated.status_code == 200
    assert generated.headers["x-request-id"]
    assert supplied.headers["x-request-id"] == "client-request_42"


@pytest.mark.parametrize("request_id", ["bad/id", "bad id", "x" * 65])
def test_malformed_request_id_is_replaced(request_id):
    headers = {"X-Request-ID": request_id} if request_id else {}
    with TestClient(app) as client:
        response = client.get("/not-a-real-route", headers=headers)
    generated = response.headers["x-request-id"]
    assert response.status_code == 404
    assert generated != request_id
    assert len(generated) == 32
    assert all(character in "0123456789abcdef" for character in generated)


def test_503_response_contains_correlation_id_and_database_metric(monkeypatch):
    from sqlalchemy.exc import OperationalError

    def unavailable():
        raise OperationalError("SELECT 1", {}, OSError("simulated failure"))

    monkeypatch.setattr("backend.app.api.routes.get_session_factory", unavailable)
    with TestClient(app) as client:
        response = client.get("/health/ready", headers={"X-Request-ID": "ready-check-1"})
    assert response.status_code == 503
    assert response.headers["x-request-id"] == "ready-check-1"
    assert response.json()["request_id"] == "ready-check-1"
    assert metrics.snapshot()["database_failures"] == [{"category": "operational", "count": 1}]
    assert "simulated failure" not in response.text


def test_unexpected_error_is_safe_and_correlated(caplog):
    test_app = FastAPI()

    @test_app.get("/fail")
    def fail():
        raise RuntimeError("private-test-body-must-not-be-logged")

    async def safe_exception_handler(_request, _error):
        return JSONResponse(status_code=500, content={"detail": "Internal server error."})

    test_app.add_exception_handler(Exception, safe_exception_handler)
    test_app.add_middleware(RequestCorrelationMiddleware)
    with TestClient(test_app, raise_server_exceptions=False) as client:
        response = client.get("/fail", headers={"X-Request-ID": "error-case-1"})
    assert response.status_code == 500
    assert response.headers["x-request-id"] == "error-case-1"
    assert "private-test-body" not in response.text


def test_concurrent_requests_receive_isolated_request_ids():
    async def send_requests():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            responses = await asyncio.gather(*(client.get("/health/live") for _ in range(20)))
        return [response.headers["x-request-id"] for response in responses]

    identifiers = asyncio.run(send_requests())
    assert len(set(identifiers)) == 20


def test_internal_metrics_have_bounded_labels_and_latency():
    measured = InternalMetrics(max_routes=2)
    measured.record_request("/api/orders", "POST", 201, 17.5)
    measured.record_request("/api/orders", "POST", 503, 800)
    measured.record_request("/unbounded/attacker-value", "WEIRD", 429, 6)
    measured.record_request("/another/attacker-value", "GET", 200, 2)
    snapshot = measured.snapshot()
    routes = {entry["route"] for entry in snapshot["requests"]}
    assert routes <= {"/api/orders", "/unbounded/attacker-value", "other"}
    assert "other" in routes
    assert any(item["status_class"] == "5xx" for item in snapshot["requests"])
    assert any(item["route"] == "/api/orders" and item["max"] == 800 for item in snapshot["request_latency_ms"])
    assert "/another/attacker-value" not in repr(snapshot)


def test_metrics_endpoint_requires_authentication():
    with TestClient(app) as client:
        response = client.get("/api/metrics")
    assert response.status_code == 401


def test_structured_logs_drop_unapproved_sensitive_fields(caplog):
    logger = logging.getLogger("observability-redaction-test")
    with caplog.at_level(logging.INFO, logger=logger.name):
        log_event(
            logger,
            logging.INFO,
            "safe_test_event",
            component="test",
            provider="groq",
            api_key="sensitive-key-value",
            token="sensitive-token-value",
            query="private user search text",
        )
    payload = json.loads(JsonLogFormatter("production").format(caplog.records[-1]))
    serialized = json.dumps(payload)
    assert payload["event"] == "safe_test_event"
    assert payload["provider"] == "groq"
    assert "sensitive-key-value" not in serialized
    assert "sensitive-token-value" not in serialized
    assert "private user search text" not in serialized


def test_llm_retry_and_fallback_metrics_are_recorded(monkeypatch):
    from backend.app.core.config import Settings
    from backend.app.llm import provider_manager

    class Model:
        def __init__(self, provider):
            self.provider = provider

        def with_structured_output(self, _schema):
            return self

        async def ainvoke(self, _messages):
            if self.provider == "groq":
                error = RuntimeError("provider timed out")
                raise error
            return {"ok": True}

    settings = Settings(
        _env_file=None,
        llm_mode="auto",
        llm_provider="groq",
        llm_fallback_order="gemini",
        llm_request_timeout_seconds=1,
        llm_max_retries=1,
        llm_retry_base_seconds=0,
        groq_api_key="test", groq_model="groq-model",
        gemini_api_key="test", gemini_model="gemini-model",
    )
    monkeypatch.setattr(provider_manager, "create_chat_model", lambda provider, settings: Model(provider))
    result, provider, _ = asyncio.run(
        provider_manager.ProviderManager(settings).parse_intent(dict, [("human", "private user text")])
    )
    snapshot = metrics.snapshot()
    assert result == {"ok": True}
    assert provider == "gemini"
    assert any(row["provider"] == "groq" and row["category"] == "timeout" for row in snapshot["llm_requests"])
    assert snapshot["llm_retries"][0]["count"] == 1
    assert snapshot["llm_fallbacks"] == [{"from_provider": "groq", "to_provider": "gemini", "count": 1}]
    assert "private user text" not in repr(snapshot)


def test_mcp_failure_metrics_use_only_known_tool_labels():
    from backend.app.mcp_server.server import observe_mcp_tool

    @observe_mcp_tool("view_cart")
    def fail_tool():
        raise RuntimeError("private tool payload")

    with pytest.raises(RuntimeError):
        fail_tool()
    snapshot = metrics.snapshot()
    assert snapshot["mcp_tools"] == [{"tool": "view_cart", "outcome": "failure", "count": 1}]
    assert "private tool payload" not in repr(snapshot)
