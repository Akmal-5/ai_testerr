"""In-memory rate limiting (H3, H8).

Works per process. With several workers put Redis behind the same interface (see DECISIONS.md).
Paid actions (quiz/interview start) use DB-based daily quotas instead, which are exact across workers.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque
from dataclasses import dataclass, field

from app.core.exceptions import RateLimitError


class SlidingWindowLimiter:
    def __init__(self, clock: callable = time.monotonic) -> None:  # type: ignore[valid-type]
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._clock = clock

    def hit(self, key: str, *, limit: int, window_seconds: int, message: str | None = None) -> None:
        now = self._clock()
        q = self._hits[key]
        while q and q[0] <= now - window_seconds:
            q.popleft()
        if len(q) >= limit:
            retry = int(window_seconds - (now - q[0])) + 1
            raise RateLimitError(message, retry_after=retry)
        q.append(now)

    def reset(self) -> None:
        self._hits.clear()


@dataclass
class _Failures:
    count: int = 0
    locked_until: float = 0.0
    first_at: float = field(default=0.0)


class LoginGuard:
    """Temporary lockout after N failed logins for the same login+IP pair."""

    def __init__(self, max_failures: int, lockout_seconds: int, clock: callable = time.monotonic) -> None:  # type: ignore[valid-type]
        self.max_failures = max_failures
        self.lockout_seconds = lockout_seconds
        self._clock = clock
        self._state: dict[str, _Failures] = defaultdict(_Failures)

    def check(self, key: str) -> None:
        state = self._state.get(key)
        if state and state.locked_until > self._clock():
            raise RateLimitError(
                "Слишком много неудачных попыток входа, попробуйте позже",
                retry_after=int(state.locked_until - self._clock()) + 1,
            )

    def failed(self, key: str) -> None:
        now = self._clock()
        state = self._state[key]
        if now - state.first_at > self.lockout_seconds:
            state.count, state.first_at = 0, now
        state.count += 1
        if state.count >= self.max_failures:
            state.locked_until = now + self.lockout_seconds
            state.count = 0

    def succeeded(self, key: str) -> None:
        self._state.pop(key, None)

    def reset(self) -> None:
        self._state.clear()
