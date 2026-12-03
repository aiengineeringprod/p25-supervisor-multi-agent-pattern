"""OpenTelemetry tracer and Prometheus metrics. Events are also persisted so the UI can show the trace."""

import os

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from prometheus_client import Counter, Histogram

SERVICE = "p25-supervisor-multi-agent"
tracer = trace.get_tracer(SERVICE, "1.0.0")

runs_finished = Counter("p25_runs", "Terminal run outcomes", ["reason"])
handoffs_total = Counter("p25_handoffs", "Worker handoffs by worker and outcome", ["worker", "outcome"])
policy_denials = Counter("p25_policy_denials", "Routing gate denials by code", ["code"])
loop_detections = Counter("p25_loop_detections", "Repeated handoffs stopped by the loop guard")
injection_flags = Counter("p25_injection_flags", "Untrusted sentences flagged as instruction-like")
tokens_used = Counter("p25_supervisor_tokens", "Supervisor model tokens by direction", ["direction"])
run_seconds = Histogram(
    "p25_run_seconds",
    "End-to-end supervised run latency",
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 20, 30, 60),
)


def configure_tracing() -> TracerProvider:
    provider = TracerProvider(resource=Resource.create({"service.name": SERVICE}))
    trace.set_tracer_provider(provider)
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    if endpoint:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint.rstrip('/')}/v1/traces")))
    return provider
