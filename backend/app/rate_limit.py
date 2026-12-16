from collections import defaultdict, deque
from threading import Lock
import time

from app.config import settings


class SlidingWindowRateLimiter:
    """Sliding-window rate limiter using Redis when available with in-process fallback."""

    def __init__(self, redis_url: str | None = None) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()
        self._redis_url = redis_url
        self._redis_client = None
        self._redis_checked = False

    def _get_redis(self):
        if self._redis_checked:
            return self._redis_client
        self._redis_checked = True
        url = self._redis_url or settings.redis_url
        if not url:
            return None
        try:
            import redis

            client = redis.from_url(url, socket_connect_timeout=0.5, socket_timeout=0.5)
            client.ping()
            self._redis_client = client
        except Exception:
            self._redis_client = None
        return self._redis_client

    def check(self, key: str, limit: int, window_seconds: int = 60, now: float | None = None) -> tuple[bool, int, int]:
        """Return (allowed, remaining, retry_after_seconds)."""
        if now is None:
            client = self._get_redis()
            if client is not None:
                try:
                    ts = time.time()
                    cutoff = ts - window_seconds
                    rkey = f"fleetiq:rl:{key}"
                    pipe = client.pipeline()
                    pipe.zremrangebyscore(rkey, "-inf", cutoff)
                    pipe.zcard(rkey)
                    _, count = pipe.execute()
                    if count >= limit:
                        oldest = client.zrange(rkey, 0, 0, withscores=True)
                        retry_after = max(1, int(window_seconds - (ts - oldest[0][1])) + 1) if oldest else window_seconds
                        return False, 0, retry_after
                    member = f"{ts}:{time.monotonic_ns()}"
                    pipe = client.pipeline()
                    pipe.zadd(rkey, {member: ts})
                    pipe.expire(rkey, window_seconds + 5)
                    pipe.execute()
                    return True, max(0, limit - (count + 1)), 0
                except Exception:
                    pass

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
