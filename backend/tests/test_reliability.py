import asyncio
from threading import Event

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

from backend.app.core.config import Settings
from backend.app.core import database
from backend.app.llm import provider_manager
from backend.app.main import app
from backend.app.services import order_simulator


def test_database_pool_uses_configured_bounds_and_pre_ping(tmp_path):
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite+pysqlite:///{tmp_path / 'pool.db'}",
        database_pool_size=3,
        database_max_overflow=4,
        database_pool_timeout_seconds=7,
        database_pool_recycle_seconds=600,
    )
    engine = database.create_database_engine(settings)
    try:
        assert engine.pool._pre_ping is True
        assert engine.pool.size() == 3
        assert engine.pool._max_overflow == 4
        assert engine.pool._timeout == 7
        assert engine.pool._recycle == 600
    finally:
        engine.dispose()


def test_transient_database_error_can_recover_after_rollback(tmp_path):
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'recover.db'}", pool_pre_ping=True)
    factory = sessionmaker(bind=engine)
    failed = False

    @event.listens_for(engine, "before_cursor_execute")
    def fail_one_statement(connection, cursor, statement, parameters, context, executemany):
        nonlocal failed
        if not failed:
            failed = True
            raise OperationalError(statement, parameters, OSError("simulated disconnect"))

    try:
        with factory() as session:
            with pytest.raises(OperationalError):
                session.execute(text("SELECT 1"))
            session.rollback()
            assert session.execute(text("SELECT 1")).scalar_one() == 1
        assert engine.pool.checkedout() == 0
    finally:
        engine.dispose()


def test_get_db_rolls_back_and_closes_failed_request_session(monkeypatch, tmp_path):
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'session.db'}")
    monkeypatch.setattr(database, "get_session_factory", lambda: sessionmaker(bind=engine))
    dependency = database.get_db()
    next(dependency)
    with pytest.raises(RuntimeError, match="request failed"):
        dependency.throw(RuntimeError("request failed"))
    assert engine.pool.checkedout() == 0
    engine.dispose()


def test_readiness_and_dependency_health_do_not_probe_llm(monkeypatch, tmp_path):
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'health.db'}")
    monkeypatch.setattr(database, "get_session_factory", lambda: sessionmaker(bind=engine))
    monkeypatch.setattr(
        "backend.app.api.routes.available_providers",
        lambda: [{"provider": "groq", "configured": True, "status": "not_tested"}],
    )
    with TestClient(app) as client:
        assert client.get("/health/live").status_code == 200
        ready = client.get("/health/ready")
        assert ready.status_code == 200
        assert ready.json()["dependencies"]["database"] == "available"
        assert client.get("/health/dependencies").json()["llm_providers"][0]["status"] == "not_tested"
    engine.dispose()


def test_readiness_returns_503_when_database_is_down(monkeypatch):
    def unavailable():
        raise OperationalError("SELECT 1", {}, OSError("simulated down"))

    monkeypatch.setattr("backend.app.api.routes.get_session_factory", unavailable)
    with TestClient(app) as client:
        assert client.get("/health/live").status_code == 200
        response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["status"] == "not_ready"
    assert "simulated down" not in response.text


class FakeModel:
    def __init__(self, call):
        self.call = call

    def with_structured_output(self, _schema):
        return self

    async def ainvoke(self, _messages):
        return await self.call()


class ProviderStatusError(Exception):
    def __init__(self, status_code: int):
        super().__init__(f"provider status {status_code}")
        self.status_code = status_code


def make_provider_settings(**changes):
    values = {
        "_env_file": None,
        "llm_mode": "auto",
        "llm_provider": "groq",
        "llm_fallback_order": "gemini",
        "groq_api_key": "test-key",
        "groq_model": "test-groq",
        "gemini_api_key": "test-key",
        "gemini_model": "test-gemini",
        "llm_request_timeout_seconds": 0.01,
        "llm_max_retries": 1,
        "llm_retry_base_seconds": 0,
    }
    values.update(changes)
    return Settings(**values)


def test_llm_timeout_retries_are_bounded_and_fall_back(monkeypatch):
    attempted = {"groq": 0, "gemini": 0}

    async def call(provider):
        attempted[provider] += 1
        if provider == "groq":
            await asyncio.sleep(1)
        return {"ok": True}

    monkeypatch.setattr(
        provider_manager,
        "create_chat_model",
        lambda provider, settings: FakeModel(lambda: call(provider)),
    )
    result, provider, _ = asyncio.run(
        provider_manager.ProviderManager(make_provider_settings()).parse_intent(
            dict, [("human", "hello")]
        )
    )
    assert result == {"ok": True}
    assert provider == "gemini"
    assert attempted == {"groq": 2, "gemini": 1}


def test_llm_rate_limit_uses_one_bounded_retry_then_fallback(monkeypatch):
    attempted = {"groq": 0, "gemini": 0}

    async def call(provider):
        attempted[provider] += 1
        if provider == "groq":
            raise ProviderStatusError(429)
        return {"ok": True}

    async def no_wait(_delay):
        return None

    monkeypatch.setattr(provider_manager, "create_chat_model", lambda provider, settings: FakeModel(lambda: call(provider)))
    monkeypatch.setattr(provider_manager.asyncio, "sleep", no_wait)
    _, provider, _ = asyncio.run(
        provider_manager.ProviderManager(make_provider_settings()).parse_intent(dict, [("human", "hello")])
    )
    assert provider == "gemini"
    assert attempted == {"groq": 2, "gemini": 1}


@pytest.mark.parametrize("failure", [ProviderStatusError(503), ConnectionError("unavailable")])
def test_llm_server_and_network_failures_retry_then_fallback(monkeypatch, failure):
    attempted = {"groq": 0, "gemini": 0}

    async def call(provider):
        attempted[provider] += 1
        if provider == "groq":
            raise failure
        return {"ok": True}

    async def no_wait(_delay):
        return None

    monkeypatch.setattr(
        provider_manager,
        "create_chat_model",
        lambda provider, settings: FakeModel(lambda: call(provider)),
    )
    monkeypatch.setattr(provider_manager.asyncio, "sleep", no_wait)
    _, provider, _ = asyncio.run(
        provider_manager.ProviderManager(make_provider_settings()).parse_intent(
            dict, [("human", "synthetic query")]
        )
    )
    assert provider == "gemini"
    assert attempted == {"groq": 2, "gemini": 1}


def test_llm_authentication_error_is_not_retried_but_fallback_is_used(monkeypatch):
    attempted = {"groq": 0, "gemini": 0}

    async def call(provider):
        attempted[provider] += 1
        if provider == "groq":
            raise ProviderStatusError(401)
        return {"ok": True}

    monkeypatch.setattr(provider_manager, "create_chat_model", lambda provider, settings: FakeModel(lambda: call(provider)))
    _, provider, _ = asyncio.run(
        provider_manager.ProviderManager(make_provider_settings()).parse_intent(dict, [("human", "hello")])
    )
    assert provider == "gemini"
    assert attempted == {"groq": 1, "gemini": 1}


def test_invalid_structured_response_falls_back(monkeypatch):
    from pydantic import BaseModel

    class Expected(BaseModel):
        answer: str

    calls = []

    async def call(provider):
        calls.append(provider)
        return {"wrong": "shape"} if provider == "groq" else {"answer": "ok"}

    monkeypatch.setattr(provider_manager, "create_chat_model", lambda provider, settings: FakeModel(lambda: call(provider)))
    result, provider, _ = asyncio.run(
        provider_manager.ProviderManager(make_provider_settings()).parse_intent(Expected, [("human", "hello")])
    )
    assert result.answer == "ok"
    assert calls == ["groq", "gemini"]
    assert provider == "gemini"


def test_unsupported_structured_tool_call_falls_back_before_any_tool_runs(monkeypatch):
    attempted = []

    class UnsupportedStructuredOutput:
        def with_structured_output(self, _schema):
            raise RuntimeError("structured tool calling is unsupported")

    def create(provider, settings):
        attempted.append(provider)
        if provider == "groq":
            return UnsupportedStructuredOutput()
        return FakeModel(lambda: asyncio.sleep(0, result={"ok": True}))

    monkeypatch.setattr(provider_manager, "create_chat_model", create)
    result, provider, _ = asyncio.run(
        provider_manager.ProviderManager(make_provider_settings()).parse_intent(
            dict, [("human", "synthetic query")]
        )
    )
    assert result == {"ok": True}
    assert provider == "gemini"
    assert attempted == ["groq", "gemini"]


def test_tool_timeout_is_not_replayed_and_mcp_client_is_closed(monkeypatch):
    from backend.agent.graph import gateway

    state = {"calls": 0, "http_closed": False, "mcp_closed": False}

    class FakeHTTPClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            state["http_closed"] = True

    class FakeMCPClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            state["mcp_closed"] = True

        async def call_tool(self, _name, _arguments):
            state["calls"] += 1
            await asyncio.Future()

    monkeypatch.setattr(gateway.httpx2, "AsyncClient", lambda **_kwargs: FakeHTTPClient())
    monkeypatch.setattr(gateway, "streamable_http_client", lambda *_args, **_kwargs: object())
    monkeypatch.setattr(gateway, "Client", lambda _transport: FakeMCPClient())

    async def cancelled_call():
        task = asyncio.create_task(
            gateway.CommerceGateway("http://api", "http://api/mcp", "token").call(
                "place_order", {"confirmation_id": "confirmed"}
            )
        )
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(cancelled_call())
    assert state == {"calls": 1, "http_closed": True, "mcp_closed": True}


def test_order_simulator_recovers_after_transient_database_failure(monkeypatch):
    stop_event = Event()
    calls = []

    class SessionContext:
        def __enter__(self):
            return object()

        def __exit__(self, *_args):
            return False

    settings = Settings(
        _env_file=None,
        order_simulator_poll_seconds=0.01,
        order_simulator_retry_base_seconds=0.01,
        order_simulator_retry_max_seconds=0.01,
    )
    monkeypatch.setattr(order_simulator, "get_settings", lambda: settings)
    monkeypatch.setattr(order_simulator, "get_session_factory", lambda: SessionContext)
    monkeypatch.setattr(order_simulator.random, "uniform", lambda low, _high: low)

    def pass_once(_session, **_kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise OperationalError("SELECT 1", {}, OSError("temporary"))
        stop_event.set()
        return 1

    monkeypatch.setattr(order_simulator, "advance_due_orders", pass_once)
    assert order_simulator.run_simulator(stop_event=stop_event) == 1
    assert len(calls) == 2


def test_simulator_stops_after_bounded_database_failures(monkeypatch):
    settings = Settings(
        _env_file=None,
        order_simulator_max_consecutive_failures=2,
        order_simulator_retry_base_seconds=0.01,
        order_simulator_retry_max_seconds=0.01,
    )
    calls = []

    class SessionContext:
        def __enter__(self):
            return object()

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(order_simulator, "get_settings", lambda: settings)
    monkeypatch.setattr(order_simulator, "get_session_factory", lambda: SessionContext)
    monkeypatch.setattr(order_simulator.random, "uniform", lambda low, _high: low)

    def always_fail(_session, **_kwargs):
        calls.append(1)
        raise OperationalError("SELECT 1", {}, OSError("temporary"))

    monkeypatch.setattr(order_simulator, "advance_due_orders", always_fail)
    with pytest.raises(OperationalError):
        order_simulator.run_simulator()
    assert len(calls) == 2


def test_application_lifespan_disposes_database_engine(monkeypatch):
    from backend.app import main

    disposed = []
    monkeypatch.setattr(main, "dispose_engine", lambda: disposed.append(True))
    with TestClient(app) as client:
        assert client.get("/health/live").status_code == 200
    assert disposed == [True]
