"""Tests for the Google ADK root_agent, ADK tool wrappers, and Mistral fallback."""

import asyncio
from types import SimpleNamespace

from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from carrer_agent.agent import (
    mistral_fallback_on_model_error,
    root_agent,
    select_primary_model,
)
from carrer_agent.tools.adk_tools import (
    calculate_risk_score_tool,
    check_emergency_signal_tool,
    check_fee_tool,
    lookup_agency_tool,
)


def test_root_agent_registers_all_safemigrate_tools() -> None:
    """Verify the Google ADK coordinator is configured with all specialist sub-agents."""
    assert root_agent.name == "safemigrate_checker"
    assert len(root_agent.sub_agents) == 5
    assert root_agent.on_model_error_callback is not None


def test_adk_tool_wrappers_return_json_dicts() -> None:
    """Verify ADK tool wrappers return clean JSON-serializable dicts and findings."""
    emergency = check_emergency_signal_tool("Help, they took my passport!")
    assert emergency["is_emergency"] is True

    agency = lookup_agency_tool(name="Lanka Horizon", phone="0112345678")
    assert agency["agency_id"] == "ag-001"
    assert agency["findings"] == []

    missing_agency = lookup_agency_tool(name="zzzz_nonexistent_agency_xyz")
    assert missing_agency["match_status"] == "not_found"
    assert len(missing_agency["findings"]) == 1

    fee = check_fee_tool(country="UAE", job_category="Hospitality", amount_lkr=90000.0)
    assert fee["status"] == "within_limit"

    verdict = calculate_risk_score_tool(
        findings=missing_agency["findings"],
        missing_key_data=False,
    )
    assert verdict["verdict"] == "Check these points"
    assert verdict["score"] == 40


def test_calculate_risk_score_tool_coerces_partial_llm_finding() -> None:
    """Verify partial/messy LLM-constructed findings do not raise ValidationError."""
    verdict = calculate_risk_score_tool(
        findings=[
            {
                "severity": "High",
                "points": ["The agency 'asliya wide' was not found."],
                "label": "not_found",
            }
        ]
    )
    assert verdict["findings"][0]["severity"] == "high"
    assert verdict["findings"][0]["checker"] == "general"


def test_select_primary_model_uses_mistral_when_google_missing(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Verify select_primary_model selects LiteLlm Mistral when GOOGLE_API_KEY is unset."""
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("SAFEMIGRATE_PROVIDER", raising=False)
    monkeypatch.delenv("SAFEMIGRATE_FALLBACK_MODEL", raising=False)
    monkeypatch.setenv("MISTRAL_API_KEY", "test-key")
    model = select_primary_model()
    assert getattr(model, "model", None) == "mistral/mistral-small-latest"


def test_select_primary_model_uses_groq_when_selected(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Verify select_primary_model selects LiteLlm Groq when SAFEMIGRATE_PROVIDER=groq."""
    monkeypatch.setenv("SAFEMIGRATE_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")
    monkeypatch.setenv("SAFEMIGRATE_GROQ_MODEL", "groq/openai/gpt-oss-20b")
    model = select_primary_model()
    assert getattr(model, "model", None) == "groq/openai/gpt-oss-20b"


def test_get_fallback_candidates_rotates_and_excludes_failed(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Verify fallback chain includes Groq models and excludes the failed model."""
    from carrer_agent.agent import _get_fallback_candidates

    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")
    monkeypatch.setenv("SAFEMIGRATE_GROQ_MODEL", "groq/openai/gpt-oss-20b")
    monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
    candidates = _get_fallback_candidates(exclude_model="groq/openai/gpt-oss-20b")
    assert candidates == ["groq/qwen/qwen3.8-27b", "groq/openai/gpt-oss-120b"]


def test_mistral_fallback_on_rate_limit_error() -> None:
    """Verify 429 rate-limit errors trigger the Mistral fallback response."""

    class _MockFallbackLlm:
        async def generate_content_async(self, llm_request, stream=False):  # type: ignore[no-untyped-def]
            _ = (llm_request, stream)
            yield LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_text(text="Mistral fallback reply")],
                )
            )

    req = LlmRequest(contents=[types.Content(role="user", parts=[types.Part.from_text(text="hi")])])
    res = asyncio.run(
        mistral_fallback_on_model_error(
            callback_context=SimpleNamespace(),  # type: ignore[arg-type]
            llm_request=req,
            error=RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded"),
            fallback_llm=_MockFallbackLlm(),
        )
    )
    assert res is not None
    assert res.content is not None
    assert res.content.parts[0].text == "Mistral fallback reply"
