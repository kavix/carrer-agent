"""Polite HTTP client for SLBFE public portals with Redis/memory caching."""

import os
import time
from typing import Optional

import httpx

from carrer_agent.cache import SafeMigrateCache, get_cache


class SlbfeHttpClient:
    """Fetches SLBFE ASP pages politely with caching and configurable TLS verification."""

    def __init__(
        self,
        cache: Optional[SafeMigrateCache] = None,
        verify_ssl: Optional[bool] = None,
        delay_seconds: float = 0.4,
        cache_ttl_seconds: int = 3600,
    ) -> None:
        self.cache = cache or get_cache()
        if verify_ssl is None:
            env_verify = os.getenv("SLBFE_VERIFY_SSL", "false").strip().lower()
            verify_ssl = env_verify in ("1", "true", "yes")
        self.verify_ssl = verify_ssl
        self.delay_seconds = delay_seconds
        self.cache_ttl_seconds = cache_ttl_seconds

    def fetch_html(self, url: str, force_refresh: bool = False) -> str:
        """Fetch HTML from an SLBFE URL, using Redis/memory cache when available."""
        cache_key = f"slbfe:html:{url}"
        if not force_refresh:
            cached = self.cache.get_json(cache_key)
            if isinstance(cached, dict) and "html" in cached:
                return str(cached["html"])

        if self.delay_seconds > 0:
            time.sleep(self.delay_seconds)

        headers = {"User-Agent": "SafeMigrate-SLBFE-Checker/0.1 (research-pilot)"}
        response = httpx.get(
            url,
            headers=headers,
            timeout=25.0,
            follow_redirects=True,
            verify=self.verify_ssl,
        )
        response.raise_for_status()
        html = response.text
        self.cache.set_json(cache_key, {"html": html}, ttl_seconds=self.cache_ttl_seconds)
        return html
