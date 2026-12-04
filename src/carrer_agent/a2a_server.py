"""A2A (Agent-to-Agent) ASGI servers for SafeMigrate services."""

import os
from functools import lru_cache
from typing import Any

from google.adk.a2a.utils.agent_to_a2a import to_a2a

from carrer_agent.agents.coordinator import build_coordinator_agent
from carrer_agent.agents.specialists import create_agency_vacancy_agent


def _resolve_a2a_endpoint(default_port: int) -> tuple[str, int, str]:
    """Return (host, port, protocol) for the advertised A2A AgentCard URL."""
    public_host = (
        os.getenv("SAFEMIGRATE_A2A_PUBLIC_HOST")
        or os.getenv("RAILWAY_PUBLIC_DOMAIN")
        or ""
    ).strip()
    if public_host:
        protocol = os.getenv("SAFEMIGRATE_A2A_PUBLIC_PROTOCOL", "https").strip() or "https"
        port = int(os.getenv("SAFEMIGRATE_A2A_PUBLIC_PORT", "443" if protocol == "https" else "80"))
        return public_host, port, protocol

    return "0.0.0.0", int(os.getenv("PORT", str(default_port))), "http"


@lru_cache(maxsize=1)
def create_agency_a2a_app() -> Any:
    """Lazily build the standalone A2A server for SLBFE agency & fee checks."""
    host, port, proto = _resolve_a2a_endpoint(8001)
    return to_a2a(create_agency_vacancy_agent(), host=host, port=port, protocol=proto)


@lru_cache(maxsize=1)
def create_safemigrate_a2a_app() -> Any:
    """Lazily build the full SafeMigrate coordinator A2A server."""
    host, port, proto = _resolve_a2a_endpoint(8002)
    return to_a2a(build_coordinator_agent(), host=host, port=port, protocol=proto)


def __getattr__(name: str) -> Any:
    """Provide lazy module-level aliases for ASGI servers (e.g. uvicorn)."""
    if name == "agency_a2a_app":
        return create_agency_a2a_app()
    if name == "safemigrate_a2a_app":
        return create_safemigrate_a2a_app()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
