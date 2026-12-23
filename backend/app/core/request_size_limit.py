from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any

ASGIMessage = dict[str, Any]
ASGIReceive = Callable[[], Awaitable[ASGIMessage]]
ASGISend = Callable[[ASGIMessage], Awaitable[None]]


class RequestSizeLimitMiddleware:
    """Bound HTTP request bodies, including requests without Content-Length."""

    def __init__(self, app: Any, maximum_bytes: int) -> None:
        self.app = app
        self.maximum_bytes = maximum_bytes

    async def __call__(self, scope: dict[str, Any], receive: ASGIReceive, send: ASGISend) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        raw_length = headers.get(b"content-length")
        if raw_length is not None:
            try:
                content_length = int(raw_length)
            except (TypeError, ValueError):
                await self._reject(send, 400, "Invalid Content-Length")
                return
            if content_length < 0:
                await self._reject(send, 400, "Invalid Content-Length")
                return
            if content_length > self.maximum_bytes:
                await self._reject(send, 413, "Request body too large")
                return

        # Pre-read at most the configured limit plus one received chunk. This
        # makes rejection independent of transfer encoding and lets the app
        # replay an accepted body without changing downstream request handling.
        buffered: deque[ASGIMessage] = deque()
        total_bytes = 0
        while True:
            message = await receive()
            if message["type"] == "http.request":
                total_bytes += len(message.get("body", b""))
                if total_bytes > self.maximum_bytes:
                    await self._reject(send, 413, "Request body too large")
                    return
                buffered.append(message)
                if not message.get("more_body", False):
                    break
            elif message["type"] == "http.disconnect":
                buffered.append(message)
                break

        async def replay_receive() -> ASGIMessage:
            if buffered:
                return buffered.popleft()
            return await receive()

        await self.app(scope, replay_receive, send)

    @staticmethod
    async def _reject(send: ASGISend, status_code: int, message: str) -> None:
        body = message.encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": status_code,
                "headers": [
                    (b"content-type", b"text/plain; charset=utf-8"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
