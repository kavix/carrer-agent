"""Tests for SafeMigrate multi-agent split and A2A protocol support."""

from fastapi.testclient import TestClient
from google.adk.agents.remote_a2a_agent import RemoteA2aAgent

from carrer_agent.a2a_server import agency_a2a_app, safemigrate_a2a_app
from carrer_agent.agents import (
    agency_vacancy_agent,
    build_coordinator_agent,
    contract_forensics_agent,
    risk_report_agent,
    safety_triage_agent,
)


def test_specialist_agents_have_focused_tools() -> None:
    """Each specialist agent owns only its domain tools."""
    assert len(safety_triage_agent.tools) == 2
    assert len(agency_vacancy_agent.tools) == 4
    assert len(contract_forensics_agent.tools) == 2
    assert len(risk_report_agent.tools) == 3


def test_coordinator_registers_all_sub_agents() -> None:
    """Local coordinator attaches all 4 specialist sub-agents."""
    coordinator = build_coordinator_agent(use_remote_a2a=False)
    names = {a.name for a in coordinator.sub_agents}
    assert names == {
        "safety_triage_agent",
        "agency_vacancy_agent",
        "contract_forensics_agent",
        "cross_validator_agent",
        "risk_report_agent",
    }


def test_coordinator_supports_remote_a2a_sub_agent() -> None:
    """Remote A2A mode wires agency_vacancy_agent via RemoteA2aAgent."""
    coordinator = build_coordinator_agent(
        use_remote_a2a=True,
        agency_a2a_url="http://localhost:8001",
    )
    remote = [a for a in coordinator.sub_agents if a.name == "agency_vacancy_agent"]
    assert len(remote) == 1
    assert isinstance(remote[0], RemoteA2aAgent)


def test_a2a_apps_serve_agent_card() -> None:
    """A2A ASGI apps expose standard AgentCard metadata."""
    with TestClient(agency_a2a_app) as client:
        resp = client.get("/.well-known/agent-card.json")
        assert resp.status_code == 200
        card = resp.json()
        assert card["name"] == "agency_vacancy_agent"

    with TestClient(safemigrate_a2a_app) as client:
        resp = client.get("/.well-known/agent-card.json")
        assert resp.status_code == 200
        assert resp.json()["name"] == "safemigrate_checker"


def test_fastapi_app_mounts_a2a_and_keeps_health() -> None:
    """FastAPI app serves both /health and A2A /.well-known/agent-card.json."""
    from carrer_agent.api.app import create_app

    with TestClient(create_app()) as client:
        assert client.get("/health").status_code == 200
        card_resp = client.get("/.well-known/agent-card.json")
        assert card_resp.status_code == 200
        assert card_resp.json()["name"] == "safemigrate_checker"
