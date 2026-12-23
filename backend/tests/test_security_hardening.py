from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.app.core.config import Settings
from backend.app.core.rate_limit import InProcessRateLimiter
from backend.app.core.request_size_limit import RequestSizeLimitMiddleware
from backend.app.main import app


def test_limiter_rejects_request_over_configured_window():
    limiter = InProcessRateLimiter()
    request = SimpleNamespace(client=SimpleNamespace(host="198.51.100.4"))
    limiter.check(request, "login", 1)
    with pytest.raises(HTTPException) as error:
        limiter.check(request, "login", 1)
    assert error.value.status_code == 429
    assert error.value.headers["Retry-After"] == "60"


def test_limiter_uses_independent_buckets_and_clients():
    limiter = InProcessRateLimiter()
    first = SimpleNamespace(client=SimpleNamespace(host="198.51.100.4"))
    second = SimpleNamespace(client=SimpleNamespace(host="198.51.100.5"))
    limiter.check(first, "login", 1)
    limiter.check(first, "search", 1)
    limiter.check(second, "login", 1)


def test_production_requires_long_jwt_secret():
    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        Settings(
            environment="production", jwt_secret_key="short",
            database_url="postgresql+psycopg://user:strong-db-pass-123456@db:5432/app",
            cors_allowed_origins="", mcp_allowed_hosts="api.twiggy.test",
            mcp_allowed_origins="",
        )
    Settings(
        environment="production", jwt_secret_key="Q7v!2rM9#kL4sP8x-T3nQ7v!2rM9#kL4sP8x",
        database_url="postgresql+psycopg://user:strong-db-pass-123456@db:5432/app",
        cors_allowed_origins="", mcp_allowed_hosts="api.twiggy.test",
        mcp_allowed_origins="",
    )


@pytest.mark.parametrize(
    "secret",
    ["replace-with-a-long-random-secret", "change-me-" + "x" * 40],
)
def test_production_rejects_placeholder_secrets(secret):
    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        Settings(
            environment="production", jwt_secret_key=secret,
            database_url="postgresql+psycopg://user:strong-db-pass-123456@db:5432/app",
            cors_allowed_origins="", mcp_allowed_hosts="api.twiggy.test",
            mcp_allowed_origins="",
        )


def test_oversized_request_body_is_rejected_before_route_processing():
    client = TestClient(app)
    response = client.post(
        "/api/auth/login",
        content=b"x" * (Settings().max_request_body_bytes + 1),
    )
    assert response.status_code == 413


def test_mcp_rate_limit_exception_is_returned_as_429(monkeypatch):
    def reject(*args, **kwargs):
        raise HTTPException(
            status_code=429,
            detail="Too many requests. Please try again shortly.",
            headers={"Retry-After": "60"},
        )

    monkeypatch.setattr("backend.app.main.rate_limiter.check", reject)
    response = TestClient(app).get("/mcp")
    assert response.status_code == 429
    assert response.headers["retry-after"] == "60"


def test_streamed_request_without_content_length_is_limited():
    async def run_request():
        downstream_called = False
        messages = iter(
            [
                {"type": "http.request", "body": b"12345", "more_body": True},
                {"type": "http.request", "body": b"67890", "more_body": False},
            ]
        )
        sent = []

        async def receive():
            return next(messages)

        async def send(message):
            sent.append(message)

        async def downstream(scope, receive, send):
            nonlocal downstream_called
            downstream_called = True

        middleware = RequestSizeLimitMiddleware(downstream, maximum_bytes=8)
        await middleware(
            {"type": "http", "method": "POST", "headers": []},
            receive,
            send,
        )
        return downstream_called, sent

    import asyncio

    called, sent = asyncio.run(run_request())
    assert not called
    assert sent[0]["status"] == 413
