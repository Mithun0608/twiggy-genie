from __future__ import annotations

from collections import Counter
from contextvars import ContextVar
from datetime import datetime, timezone
import json
import logging
import re
from threading import Lock
from time import perf_counter
from typing import Any
from uuid import uuid4

from starlette.types import ASGIApp, Message, Receive, Scope, Send
from starlette.responses import JSONResponse

REQUEST_ID_HEADER = b"x-request-id"
_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_REQUEST_ID: ContextVar[str | None] = ContextVar("twiggy_request_id", default=None)
_PROVIDERS = frozenset({"groq", "gemini", "openrouter", "ollama"})
_MCP_TOOLS = frozenset({
    "search_restaurants", "get_menu", "add_to_cart", "view_cart",
    "preview_order", "place_order", "track_order", "cancel_order",
})
_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"})
_OUTCOMES = frozenset({"success", "failure", "rejected", "timeout"})
_CATEGORIES = frozenset({
    "timeout", "rate_limit", "authentication", "unavailable", "invalid_response",
    "configuration", "policy", "not_found", "database", "success", "other",
})
_SAFE_LOG_FIELDS = frozenset({
    "route", "method", "status", "status_class", "duration_ms", "category",
    "provider", "operation", "outcome", "retry", "attempt", "limit",
    "fallback_provider", "tool", "count", "environment", "phase", "mode",
    "keyword_candidates", "semantic_candidates", "result_candidates",
})


def current_request_id() -> str | None:
    return _REQUEST_ID.get()


def _label(value: str, allowed: frozenset[str]) -> str:
    return value if value in allowed else "other"


def _safe_log_value(value: object) -> str | int | float | bool | None:
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    if isinstance(value, str):
        return value[:128]
    return None


def log_event(
    logger: logging.Logger,
    level: int,
    event: str,
    *,
    component: str,
    **fields: object,
) -> None:
    safe_fields = {
        name: _safe_log_value(value)
        for name, value in fields.items()
        if name in _SAFE_LOG_FIELDS
    }
    logger.log(
        level,
        event,
        extra={
            "observability_event": event,
            "observability_component": component[:64],
            "observability_fields": safe_fields,
        },
    )


class _BaseFormatter(logging.Formatter):
    service = "twiggy-genie-api"

    def _payload(self, record: logging.LogRecord) -> dict[str, object]:
        event = getattr(record, "observability_event", record.getMessage())
        payload: dict[str, object] = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "service": self.service,
            "environment": getattr(self, "environment", "development"),
            "component": getattr(record, "observability_component", record.name),
            "request_id": current_request_id(),
            "event": event,
        }
        fields = getattr(record, "observability_fields", None)
        if isinstance(fields, dict):
            payload.update(fields)
        return payload


class JsonLogFormatter(_BaseFormatter):
    def __init__(self, environment: str) -> None:
        super().__init__()
        self.environment = environment

    def format(self, record: logging.LogRecord) -> str:
        return json.dumps(self._payload(record), separators=(",", ":"), ensure_ascii=True)


class ReadableLogFormatter(_BaseFormatter):
    def __init__(self, environment: str) -> None:
        super().__init__()
        self.environment = environment

    def format(self, record: logging.LogRecord) -> str:
        payload = self._payload(record)
        request_id = payload["request_id"] or "-"
        fields = getattr(record, "observability_fields", {})
        field_text = " ".join(f"{key}={value}" for key, value in fields.items())
        return (
            f"{payload['timestamp']} {payload['level']} {payload['component']} "
            f"environment={self.environment} request_id={request_id} "
            f"{payload['event']} {field_text}"
        )


def configure_logging(environment: str, level: int = logging.INFO) -> None:
    root = logging.getLogger()
    if getattr(root, "_twiggy_observability_configured", False):
        return
    handler = logging.StreamHandler()
    formatter = (
        JsonLogFormatter(environment)
        if environment.casefold() in {"production", "prod"}
        else ReadableLogFormatter(environment)
    )
    handler.setFormatter(formatter)
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)
    root._twiggy_observability_configured = True  # type: ignore[attr-defined]


class InternalMetrics:
    """Bounded-cardinality process-local counters and latency summaries."""

    def __init__(self, max_routes: int = 128) -> None:
        self._lock = Lock()
        self._max_routes = max_routes
        self.reset()

    def reset(self) -> None:
        with getattr(self, "_lock", Lock()):
            self._routes: set[str] = set()
            self._requests: Counter[tuple[str, str, str]] = Counter()
            self._request_latency: Counter[tuple[str, str]] = Counter()
            self._request_latency_total_ms: Counter[str] = Counter()
            self._request_latency_max_ms: dict[str, float] = {}
            self._llm: Counter[tuple[str, str, str, str]] = Counter()
            self._llm_latency_total_ms: Counter[tuple[str, str]] = Counter()
            self._llm_latency_count: Counter[tuple[str, str]] = Counter()
            self._llm_retries: Counter[tuple[str, str]] = Counter()
            self._llm_fallbacks: Counter[tuple[str, str]] = Counter()
            self._database_failures: Counter[str] = Counter()
            self._mcp_tools: Counter[tuple[str, str]] = Counter()
            self._orders: Counter[tuple[str, str, str]] = Counter()

    def _route(self, route: str) -> str:
        if route in self._routes:
            return route
        if len(self._routes) < self._max_routes:
            self._routes.add(route)
            return route
        return "other"

    def record_request(self, route: str, method: str, status: int | None, duration_ms: float) -> None:
        method = method if method in _METHODS else "OTHER"
        status_class = f"{status // 100}xx" if status and 100 <= status <= 599 else "none"
        with self._lock:
            route = self._route(route)
            self._requests[(route, method, status_class)] += 1
            bucket = next(
                (str(bound) for bound in (5, 10, 25, 50, 100, 250, 500, 1000, 2500, 5000) if duration_ms <= bound),
                "+Inf",
            )
            self._request_latency[(route, bucket)] += 1
            self._request_latency_total_ms[route] += int(duration_ms)
            self._request_latency_max_ms[route] = max(
                duration_ms, self._request_latency_max_ms.get(route, 0.0)
            )

    def record_llm(
        self, provider: str, operation: str, outcome: str, category: str, duration_ms: float
    ) -> None:
        provider = _label(provider, _PROVIDERS)
        operation = operation if operation in {"intent", "provider_test"} else "other"
        outcome = _label(outcome, _OUTCOMES)
        category = _label(category, _CATEGORIES)
        with self._lock:
            self._llm[(provider, operation, outcome, category)] += 1
            self._llm_latency_total_ms[(provider, operation)] += int(duration_ms)
            self._llm_latency_count[(provider, operation)] += 1

    def record_llm_retry(self, provider: str, category: str) -> None:
        with self._lock:
            self._llm_retries[(_label(provider, _PROVIDERS), _label(category, _CATEGORIES))] += 1

    def record_llm_fallback(self, provider: str, fallback_provider: str) -> None:
        with self._lock:
            self._llm_fallbacks[(_label(provider, _PROVIDERS), _label(fallback_provider, _PROVIDERS))] += 1

    def record_database_failure(self, category: str) -> None:
        with self._lock:
            self._database_failures[_label(category, frozenset({"operational", "pool_timeout", "other"}))] += 1

    def record_mcp_tool(self, tool: str, outcome: str) -> None:
        with self._lock:
            self._mcp_tools[(_label(tool, _MCP_TOOLS), _label(outcome, _OUTCOMES))] += 1

    def record_order(self, operation: str, outcome: str, category: str = "other") -> None:
        operation = operation if operation in {"place", "cancel"} else "other"
        with self._lock:
            self._orders[(operation, _label(outcome, _OUTCOMES), _label(category, _CATEGORIES))] += 1

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            return {
                "request_total": sum(self._requests.values()),
                "client_error_total": sum(
                    count for (_route, _method, status), count in self._requests.items() if status == "4xx"
                ),
                "server_error_total": sum(
                    count for (_route, _method, status), count in self._requests.items() if status == "5xx"
                ),
                "requests": [
                    {"route": route, "method": method, "status_class": status, "count": count}
                    for (route, method, status), count in sorted(self._requests.items())
                ],
                "request_latency_ms": [
                    {
                        "route": route,
                        "count": sum(value for (key_route, _), value in self._request_latency.items() if key_route == route),
                        "total": self._request_latency_total_ms[route],
                        "max": round(self._request_latency_max_ms.get(route, 0.0), 2),
                        "buckets": {
                            bucket: self._request_latency[(route, bucket)]
                            for bucket in ("5", "10", "25", "50", "100", "250", "500", "1000", "2500", "5000", "+Inf")
                        },
                    }
                    for route in sorted(self._routes | set(self._request_latency_total_ms))
                ],
                "llm_requests": [
                    {"provider": p, "operation": op, "outcome": result, "category": category, "count": count}
                    for (p, op, result, category), count in sorted(self._llm.items())
                ],
                "llm_latency_ms": [
                    {"provider": p, "operation": op, "count": self._llm_latency_count[(p, op)], "total": total}
                    for (p, op), total in sorted(self._llm_latency_total_ms.items())
                ],
                "llm_retries": [
                    {"provider": p, "category": category, "count": count}
                    for (p, category), count in sorted(self._llm_retries.items())
                ],
                "llm_fallbacks": [
                    {"from_provider": p, "to_provider": fallback, "count": count}
                    for (p, fallback), count in sorted(self._llm_fallbacks.items())
                ],
                "database_failures": [
                    {"category": category, "count": count}
                    for category, count in sorted(self._database_failures.items())
                ],
                "mcp_tools": [
                    {"tool": tool, "outcome": outcome, "count": count}
                    for (tool, outcome), count in sorted(self._mcp_tools.items())
                ],
                "orders": [
                    {"operation": operation, "outcome": outcome, "category": category, "count": count}
                    for (operation, outcome, category), count in sorted(self._orders.items())
                ],
            }


metrics = InternalMetrics()


class RequestCorrelationMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = [value.decode("latin-1") for key, value in scope.get("headers", []) if key.lower() == REQUEST_ID_HEADER]
        supplied = incoming[0] if len(incoming) == 1 else ""
        request_id = supplied if _REQUEST_ID_PATTERN.fullmatch(supplied) else uuid4().hex
        token = _REQUEST_ID.set(request_id)
        state = scope.setdefault("state", {})
        state["request_id"] = request_id
        method_value = scope.get("method", "OTHER").upper()
        method = method_value if method_value in _METHODS else "OTHER"
        status: int | None = None
        started = perf_counter()

        async def send_with_request_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = [
                    (key, value)
                    for key, value in message.get("headers", [])
                    if key.lower() != REQUEST_ID_HEADER
                ]
                headers.append((REQUEST_ID_HEADER, request_id.encode("ascii")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception:
            log_event(logging.getLogger("backend.api"), logging.ERROR,
                      "request_failed_unexpectedly", component="api", category="other")
            if status is not None:
                raise
            response = JSONResponse(
                status_code=500,
                content={"detail": "Internal server error.", "request_id": request_id},
            )
            await response(scope, receive, send_with_request_id)
        finally:
            elapsed_ms = (perf_counter() - started) * 1000
            route_obj = scope.get("route")
            route = getattr(route_obj, "path", "unmatched")
            if not isinstance(route, str) or len(route) > 160:
                route = "other"
            metrics.record_request(route, method, status, elapsed_ms)
            log_event(
                logging.getLogger("backend.request"),
                logging.INFO,
                "http_request_complete",
                component="http",
                route=route,
                method=method,
                status=status or 499,
                status_class=f"{status // 100}xx" if status else "cancelled",
                duration_ms=round(elapsed_ms, 2),
            )
            _REQUEST_ID.reset(token)
