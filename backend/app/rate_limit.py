from collections import defaultdict, deque
from threading import Lock
import time


class SlidingWindowRateLimiter:
    """Thread-safe in-process sliding-window rate limiter keyed by client and bucket."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, key: str, limit: int, window_seconds: int = 60, now: float | None = None) -> tuple[bool, int, int]:
        """Return (allowed, remaining, retry_after_seconds)."""
        ts = time.monotonic() if now is None else now
        cutoff = ts - window_seconds
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= limit:
                retry_after = max(1, int(window_seconds - (ts - q[0])) + 1)
                return False, 0, retry_after
            q.append(ts)
            return True, limit - len(q), 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


rate_limiter = SlidingWindowRateLimiter()
