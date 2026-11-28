"""In-memory TTL cache for SafeMigrate."""

import json
import time
from typing import Any, Optional


class SafeMigrateCache:
    """Simple in-process TTL dictionary cache for SLBFE pages and lookups."""

    def __init__(self) -> None:
        self._memory: dict[str, tuple[float, str]] = {}

    @property
    def backend_name(self) -> str:
        """Always 'memory'."""
        return "memory"

    def get_json(self, key: str) -> Optional[Any]:
        """Fetch a JSON-serialized value by key, or None if missing/expired."""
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
        self._memory[key] = (time.monotonic() + ttl_seconds, json.dumps(value))

    def delete(self, key: str) -> None:
        """Remove a cached key."""
        self._memory.pop(key, None)


_DEFAULT_CACHE: Optional[SafeMigrateCache] = None


def get_cache() -> SafeMigrateCache:
    """Return the singleton SafeMigrateCache instance."""
    global _DEFAULT_CACHE
    if _DEFAULT_CACHE is None:
        _DEFAULT_CACHE = SafeMigrateCache()
    return _DEFAULT_CACHE
