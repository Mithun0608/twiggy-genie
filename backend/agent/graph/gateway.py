from __future__ import annotations

import logging
from typing import Any

import httpx
import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from backend.app.core.observability import log_event, metrics


class GenieToolError(RuntimeError):
    """A safe, user-facing error from the commerce API or MCP tool."""


class CommerceGateway:
    """Authenticated adapter for Twiggy's public MCP tools and REST cart edits."""

    def __init__(self, api_url: str, mcp_url: str, bearer_token: str) -> None:
        self.api_url = api_url.rstrip("/")
        self.mcp_url = mcp_url
        self.bearer_token = bearer_token

    async def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {self.bearer_token}"}
        try:
            async with httpx2.AsyncClient(headers=headers, timeout=30) as client_http:
                async with Client(
                    streamable_http_client(self.mcp_url, http_client=client_http)
                ) as client:
                    result = await client.call_tool(name, arguments)
            if result.is_error:
                error_text = "The commerce tool could not complete that action."
                if result.structured_content:
                    error_text = str(
                        result.structured_content.get("message", error_text)
                    )
                raise GenieToolError(error_text)
            if result.structured_content is None:
                metrics.record_mcp_tool(name, "failure")
                log_event(logging.getLogger("backend.mcp.gateway"), logging.WARNING,
                          "mcp_tool_response_invalid", component="mcp",
                          tool=name, outcome="failure", category="invalid_response")
                raise GenieToolError("The commerce tool returned no structured result.")
            return result.structured_content
        except GenieToolError:
            raise
        except Exception as error:
            category = "timeout" if "timeout" in type(error).__name__.casefold() else "unavailable"
            metrics.record_mcp_tool(name, "failure")
            log_event(logging.getLogger("backend.mcp.gateway"), logging.WARNING,
                      "mcp_gateway_call_failed", component="mcp", tool=name,
                      outcome="failure", category=category)
            data = getattr(error, "data", None)
            if isinstance(data, dict):
                message = data.get("message")
                if isinstance(message, str):
                    raise GenieToolError(message) from error
            raise GenieToolError(
                "I could not reach the commerce tools. Please try again shortly."
            ) from error

    async def request(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None = None,
    ) -> Any:
        headers = {"Authorization": f"Bearer {self.bearer_token}"}
        try:
            async with httpx.AsyncClient(
                base_url=self.api_url, headers=headers, timeout=30
            ) as client:
                response = await client.request(method, path, json=json)
            if response.is_error:
                detail = response.json().get("detail")
                raise GenieToolError(
                    str(detail) if detail else "The commerce API rejected the request."
                )
            if response.status_code == 204:
                return None
            return response.json()
        except GenieToolError:
            raise
        except Exception as error:
            category = "timeout" if "timeout" in type(error).__name__.casefold() else "unavailable"
            log_event(logging.getLogger("backend.mcp.gateway"), logging.WARNING,
                      "commerce_api_request_failed", component="mcp",
                      outcome="failure", category=category)
            raise GenieToolError(
                "I could not reach the commerce API. Please try again shortly."
            ) from error
