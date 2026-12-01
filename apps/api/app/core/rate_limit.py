"""API request limits; shared mode uses atomic counters in PostgreSQL."""
import hashlib
import threading
import time
from collections import defaultdict, deque

from sqlalchemy import text

from app.core.db import engine


class RateLimiter:
    def __init__(self, limit: int = 120, window: int = 60, clock=time.monotonic):
        self.limit, self.window, self.clock = limit, window, clock
        self._hits = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> int:
        """Return seconds to wait (zero when allowed)."""
        now = self.clock()
        with self._lock:
            if len(self._hits) >= 10000 and key not in self._hits:
                for old_key in list(self._hits):
                    hits = self._hits[old_key]
                    if not hits or hits[-1] <= now - self.window:
                        del self._hits[old_key]
                if len(self._hits) >= 10000:
                    self._hits.pop(next(iter(self._hits)))
            hits = self._hits[key]
            while hits and hits[0] <= now - self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                return max(1, int(hits[0] + self.window - now) + 1)
            hits.append(now)
            return 0


limiter = RateLimiter()


class SharedRateLimiter:
    def __init__(self, limit: int = 120, window: int = 60, clock=time.time, engine_factory=engine):
        self.limit, self.window, self.clock = limit, window, clock
        self.engine_factory = engine_factory
        self._checks = 0
        self._lock = threading.Lock()

    def check(self, key: str) -> int:
        """One atomic upsert across instances; return retry seconds when blocked."""
        now = self.clock()
        bucket = int(now // self.window)
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
        with self.engine_factory().begin() as connection:
            hits = connection.execute(text("""
                INSERT INTO request_rate_limits (key_hash, bucket, hits)
                VALUES (:key_hash, :bucket, 1)
                ON CONFLICT (key_hash, bucket)
                DO UPDATE SET hits = request_rate_limits.hits + 1
                RETURNING hits
            """), {"key_hash": digest, "bucket": bucket}).scalar_one()
            with self._lock:
                self._checks += 1
                cleanup = self._checks % 256 == 0
            if cleanup:
                connection.execute(text("DELETE FROM request_rate_limits WHERE bucket < :old_bucket"),
                                   {"old_bucket": bucket - max(1, 86400 // self.window)})
        return max(1, int((bucket + 1) * self.window - now + .999)) if hits > self.limit else 0


shared_limiter = SharedRateLimiter()
