"""Tests for WSO2 Agent Manager OpenTelemetry tracing."""

from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from carrer_agent.observability import configure_tracing, trace_agent_step


def test_tracing_records_wso2_agent_manager_attributes() -> None:
    """Spans include wso2.agent.id resource attribute and custom span tags."""
    exporter = InMemorySpanExporter()
    provider = configure_tracing(service_name="safemigrate-test")
    provider.add_span_processor(SimpleSpanProcessor(exporter))

    with trace_agent_step("safemigrate.check_agency", {"agency.name": "Lanka Horizon"}):
        pass

    spans = exporter.get_finished_spans()
    assert len(spans) == 1
    assert spans[0].name == "safemigrate.check_agency"
    assert spans[0].attributes["agency.name"] == "Lanka Horizon"
    assert spans[0].resource.attributes["wso2.agent.id"] == "safemigrate-checker"
