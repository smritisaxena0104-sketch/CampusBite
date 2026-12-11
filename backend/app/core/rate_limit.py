from math import ceil
from threading import Lock
from time import monotonic
from typing import Callable

from fastapi import Request

from backend.app.core.errors import AppError


RATE_LIMITS: dict[str, tuple[int, int]] = {
    "auth.login": (5, 60),
    "auth.register": (5, 3600),
    "orders.create": (20, 60),
    "insights.orders": (10, 60),
    "payments.initiate": (10, 60),
    "refunds.create": (10, 3600),
    "reviews.create": (10, 3600),
}


class InMemoryRateLimiter:
    def __init__(self) -> None:
        self._windows: dict[tuple[str, str], tuple[float, int, int]] = {}
        self._lock = Lock()

    def check(
        self,
        scope: str,
        key: str,
        limit: int,
        window_seconds: int,
    ) -> tuple[bool, int]:
        if limit < 1 or window_seconds < 1:
            raise ValueError("Rate limits and windows must be positive")

        now = monotonic()
        identity = (scope, key)
        with self._lock:
            started_at, count, stored_window = self._windows.get(
                identity,
                (now, 0, window_seconds),
            )
            if now - started_at >= stored_window:
                started_at, count, stored_window = now, 0, window_seconds
            if count >= limit:
                return False, max(
                    1,
                    ceil(stored_window - (now - started_at)),
                )

            self._windows[identity] = (
                started_at,
                count + 1,
                stored_window,
            )
            if len(self._windows) > 10_000:
                self._windows = {
                    item: state
                    for item, state in self._windows.items()
                    if now - state[0] < state[2]
                }
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._windows.clear()


rate_limiter = InMemoryRateLimiter()


def rate_limit(scope: str) -> Callable[[Request], None]:
    try:
        limit, window_seconds = RATE_LIMITS[scope]
    except KeyError as exc:
        raise ValueError(f"No rate-limit policy configured for {scope}") from exc

    def enforce_rate_limit(request: Request) -> None:
        client = request.client
        remote_host = client.host if client is not None else "unknown"
        namespace = getattr(request.app.state, "rate_limit_namespace", "application")
        key = f"{namespace}:{remote_host}"
        allowed, retry_after = rate_limiter.check(
            scope,
            key,
            limit,
            window_seconds,
        )
        if not allowed:
            raise AppError(
                status_code=429,
                code="RATE_LIMIT_EXCEEDED",
                message="Too many requests. Please try again later.",
                headers={"Retry-After": str(retry_after)},
            )

    enforce_rate_limit.__name__ = f"rate_limit_{scope.replace('.', '_')}"
    return enforce_rate_limit
