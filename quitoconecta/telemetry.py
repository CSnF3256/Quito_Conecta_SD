"""HTTP metrics and optional OTLP tracing for each process."""
import os
from time import perf_counter

from fastapi import Request
from fastapi.responses import Response
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.trace.sampling import ParentBased, TraceIdRatioBased
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

HTTP = Histogram("qc_http_request_duration_seconds", "HTTP request duration", ["method", "route", "status"])
EVENTS = Counter("qc_events", "Messaging operations", ["operation"])
TRACE_CONTEXT = TraceContextTextMapPropagator()
TRACER = trace.get_tracer("quitoconecta")


def install(app, name):
    endpoint = os.getenv("QC_OTLP_TRACES_ENDPOINT")
    if endpoint:
        provider = TracerProvider(
            resource=Resource.create({"service.name": f"qc-{name.lower()}"}),
            sampler=ParentBased(TraceIdRatioBased(float(os.getenv("QC_TRACE_RATIO", "1")))),
        )
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint, timeout=3)))
        trace.set_tracer_provider(provider)
        FastAPIInstrumentor.instrument_app(app, excluded_urls="health,ready,metrics")
        if name == "Gateway":
            HTTPXClientInstrumentor().instrument()

    @app.middleware("http")
    async def observe(request: Request, call_next):
        started = perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            if request.url.path not in {"/health", "/ready", "/metrics"}:
                route = getattr(request.scope.get("route"), "path", "unmatched")
                method = request.method if request.method in {"GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"} else "OTHER"
                HTTP.labels(method, route, str(status)).observe(perf_counter() - started)

    @app.get("/metrics", include_in_schema=False)
    def metrics():
        return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})
