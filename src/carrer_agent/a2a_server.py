"""A2A (Agent-to-Agent) ASGI servers for SafeMigrate services."""

import os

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


_agency_host, _agency_port, _agency_proto = _resolve_a2a_endpoint(8001)
_coord_host, _coord_port, _coord_proto = _resolve_a2a_endpoint(8002)

# Standalone A2A server for external NGOs / partner bots querying SLBFE agency & fee checks.
agency_a2a_app = to_a2a(
    create_agency_vacancy_agent(),
    host=_agency_host,
    port=_agency_port,
    protocol=_agency_proto,
)

# Full SafeMigrate A2A server exposing the multi-agent coordinator.
safemigrate_a2a_app = to_a2a(
    build_coordinator_agent(),
    host=_coord_host,
    port=_coord_port,
    protocol=_coord_proto,
)
