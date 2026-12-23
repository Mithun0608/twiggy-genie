from collections import defaultdict, deque
from threading import Lock
from time import monotonic

from fastapi import HTTPException, Request


class InProcessRateLimiter:
    """Small bounded-window limiter suitable for a single API process."""

    def __init__(self, maximum_keys: int = 20_000) -> None:
        self._events: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._lock = Lock()
        self._maximum_keys = maximum_keys

    def check(self, request: Request, bucket: str, limit: int, window: int = 60) -> None:
        host = request.client.host if request.client else "unknown"
        key = (bucket, host)
        now = monotonic()
        with self._lock:
            if len(self._events) >= self._maximum_keys and key not in self._events:
                # Avoid unbounded attacker-controlled key growth.
                oldest = min(self._events, key=lambda item: self._events[item][0] if self._events[item] else now)
                del self._events[oldest]
            events = self._events[key]
            while events and events[0] <= now - window:
                events.popleft()
            if len(events) >= limit:
                raise HTTPException(status_code=429, detail="Too many requests. Please try again shortly.", headers={"Retry-After": str(window)})
            events.append(now)


rate_limiter = InProcessRateLimiter()
