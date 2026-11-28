"""Redis cache with automatic in-memory TTL fallback for SafeMigrate."""

import json
import os
import time
from typing import Any, Optional

import redis


class SafeMigrateCache:
    """Caches SLBFE pages, agency lookups, and job order queries.

    Uses Redis when `REDIS_URL` is configured and reachable; otherwise falls
    back seamlessly to an in-process TTL dictionary so local dev and unit
    tests work without a running Redis server.
    """

    def __init__(self, redis_url: Optional[str] = None) -> None:
        self._memory: dict[str, tuple[float, str]] = {}
        self._redis: Optional[redis.Redis] = None
        url = (redis_url if redis_url is not None else os.getenv("REDIS_URL", "")).strip()
        if url:
            try:
                client = redis.from_url(url, decode_responses=True, socket_timeout=1.5)
                client.ping()
                self._redis = client
            except Exception:
                self._redis = None

    @property
    def backend_name(self) -> str:
        """Return 'redis' when connected to Redis, else 'memory'."""
        return "redis" if self._redis is not None else "memory"

    def get_json(self, key: str) -> Optional[Any]:
        """Fetch a JSON-serialized value by key, or None if missing/expired."""
        if self._redis is not None:
            try:
                raw = self._redis.get(key)
                return json.loads(raw) if raw is not None else None
            except Exception:
                pass

        entry = self._memory.get(key)
        if entry is None:
            return None
        expires_at, raw = entry
        if expires_at < time.monotonic():
            self._memory.pop(key, None)
            return None
        return json.loads(raw)

    def set_json(self, key: str, value: Any, ttl_seconds: int = 3600) -> None:
        """Store a JSON-serializable value with a TTL in seconds."""
        raw = json.dumps(value)
        if self._redis is not None:
            try:
                self._redis.setex(key, ttl_seconds, raw)
                return
            except Exception:
                pass

        self._memory[key] = (time.monotonic() + ttl_seconds, raw)

    def delete(self, key: str) -> None:
        """Remove a cached key."""
        if self._redis is not None:
            try:
                self._redis.delete(key)
            except Exception:
                pass
        self._memory.pop(key, None)


_DEFAULT_CACHE: Optional[SafeMigrateCache] = None


def get_cache() -> SafeMigrateCache:
    """Return the singleton SafeMigrateCache instance."""
    global _DEFAULT_CACHE
    if _DEFAULT_CACHE is None:
        _DEFAULT_CACHE = SafeMigrateCache()
    return _DEFAULT_CACHE
