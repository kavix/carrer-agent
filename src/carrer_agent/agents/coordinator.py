"""Coordinator agent orchestrating local specialists or remote A2A services."""

import os

from google.adk.agents import Agent
from google.adk.agents.remote_a2a_agent import RemoteA2aAgent

from carrer_agent.agents.specialists import (
    create_agency_vacancy_agent,
    create_contract_forensics_agent,
    create_cross_validator_agent,
    create_risk_report_agent,
    create_safety_triage_agent,
)
from carrer_agent.model_router import fallback_on_model_error, select_primary_model

COORDINATOR_INSTRUCTION = """You are SafeMigrate, coordinating Sri Lankan migrant worker verification.
1. Always route through `safety_triage_agent` first for emergencies.
2. Delegate agency/vacancy/fee checks to `agency_vacancy_agent`.
3. Delegate ad/contract checks to `contract_forensics_agent`.
4. Delegate final scoring and multilingual reporting (si/ta/en) to `risk_report_agent`.
Never claim a job is 'safe'; always cite sources and SLBFE 1989.
Always reply to the user in clear, plain human language — never output raw Python dicts or JSON."""


def build_coordinator_agent(
    use_remote_a2a: bool = False,
    agency_a2a_url: str = "http://localhost:8001",
) -> Agent:
    """Build a fresh SafeMigrate coordinator agent with local or remote A2A sub-agents."""
    agency_subagent: Agent | RemoteA2aAgent
    if use_remote_a2a:
        agency_subagent = RemoteA2aAgent(
            name="agency_vacancy_agent",
            description="Remote A2A SLBFE agency, vacancy, and fee verification service.",
            agent_card=f"{agency_a2a_url.rstrip('/')}/.well-known/agent-card.json",
        )
    else:
        agency_subagent = create_agency_vacancy_agent()

    return Agent(
        name="safemigrate_checker",
        model=select_primary_model(),
        description=(
            "Coordinates SafeMigrate safety triage, SLBFE agency/vacancy/fee checks, "
            "contract forensics, and multilingual risk reporting."
        ),
        instruction=COORDINATOR_INSTRUCTION,
        on_model_error_callback=fallback_on_model_error,
        sub_agents=[
            create_safety_triage_agent(),
            agency_subagent,
            create_contract_forensics_agent(),
            create_cross_validator_agent(),
            create_risk_report_agent(),
        ],
    )


def get_default_coordinator() -> Agent:
    """Build the default coordinator using SAFEMIGRATE_USE_REMOTE_A2A env var."""
    use_remote = os.getenv("SAFEMIGRATE_USE_REMOTE_A2A", "").strip().lower() in ("1", "true", "yes")
    a2a_url = os.getenv("SAFEMIGRATE_AGENCY_A2A_URL", "http://localhost:8001")
    return build_coordinator_agent(use_remote_a2a=use_remote, agency_a2a_url=a2a_url)
