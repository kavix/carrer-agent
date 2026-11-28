"""OpenTelemetry tracing configured for WSO2 Agent Manager and OTLP collectors."""

import os
from contextlib import contextmanager
from typing import Any, Iterator, Optional

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter

_TRACING_CONFIGURED = False


def configure_tracing(
    service_name: str = "safemigrate",
    exporter: Optional[SpanExporter] = None,
) -> TracerProvider:
    """Initialize OpenTelemetry TracerProvider with WSO2 Agent Manager attributes."""
    global _TRACING_CONFIGURED

    existing = trace.get_tracer_provider()
    if _TRACING_CONFIGURED and isinstance(existing, TracerProvider):
        if exporter is not None:
            existing.add_span_processor(BatchSpanProcessor(exporter))
        return existing

    agent_id = os.getenv("WSO2_AGENT_ID", "safemigrate-checker")
    environment = os.getenv("SAFEMIGRATE_ENV", "development")

    resource = Resource.create(
        {
            "service.name": service_name,
            "wso2.agent.id": agent_id,
            "wso2.agent.framework": "google-adk",
            "deployment.environment": environment,
        }
    )
    provider = TracerProvider(resource=resource)

    otlp_endpoint = (
        os.getenv("AMP_OTEL_ENDPOINT", "").strip()
        or os.getenv("WSO2_AGENT_MANAGER_OTLP_ENDPOINT", "").strip()
        or os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
    )
    if exporter is not None:
        provider.add_span_processor(BatchSpanProcessor(exporter))
    elif otlp_endpoint:
        headers: dict[str, str] = {}
        api_key = (
            os.getenv("AMP_AGENT_API_KEY", "").strip()
            or os.getenv("WSO2_AGENT_MANAGER_API_KEY", "").strip()
        )
        if api_key and api_key not in (
            "your-amp-agent-api-key",
            "your-wso2-agent-manager-api-key",
        ):
            headers["Authorization"] = f"Bearer {api_key}"
            headers["x-amp-api-key"] = api_key
        endpoint_url = (
            otlp_endpoint
            if otlp_endpoint.endswith("/v1/traces")
            else f"{otlp_endpoint.rstrip('/')}/v1/traces"
        )
        provider.add_span_processor(
            BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint_url, headers=headers))
        )

    trace.set_tracer_provider(provider)
    _TRACING_CONFIGURED = True
    return provider


@contextmanager
def trace_agent_step(
    span_name: str,
    attributes: Optional[dict[str, Any]] = None,
) -> Iterator[trace.Span]:
    """Trace a SafeMigrate agent/checker step as an OpenTelemetry span."""
    tracer = trace.get_tracer("carrer_agent")
    with tracer.start_as_current_span(span_name) as span:
        if attributes:
            for key, value in attributes.items():
                if value is not None:
                    span.set_attribute(key, value)
        yield span
