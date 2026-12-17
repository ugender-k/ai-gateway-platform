"""Per-worker instruments. Only fixed names and low-cardinality outcomes."""

import asyncio
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager

from opentelemetry import trace
from opentelemetry.context import Context
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import (
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    start_http_server,
)

from .config import Settings
from .control import Admission

BUCKETS = (
    0.001,
    0.005,
    0.01,
    0.02,
    0.05,
    0.1,
    0.25,
    0.5,
    1,
    2,
    5,
    10,
    30,
    60,
    120,
    600,
)


def exporting_provider(service: str, endpoint: str) -> TracerProvider:
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

    provider = TracerProvider(
        resource=Resource({"service.name": service}), shutdown_on_exit=False
    )
    provider.add_span_processor(
        BatchSpanProcessor(
            OTLPSpanExporter(endpoint=endpoint, timeout=2),
            schedule_delay_millis=500,
            max_queue_size=2048,
        )
    )
    return provider


class Telemetry:
    def __init__(
        self,
        settings: Settings,
        gate: Admission,
        provider: TracerProvider | None = None,
    ):
        self.registry = CollectorRegistry()
        self.provider = provider
        if settings.trace_endpoint and provider is None:
            self.provider = exporting_provider(
                "ai-gateway", str(settings.trace_endpoint)
            )
        self.tracer = (
            self.provider.get_tracer("ai_gateway")
            if self.provider
            else trace.NoOpTracer()
        )
        self.cache = Counter(
            "gateway_exact_cache",
            "Eligible exact cache lookups",
            ["result"],
            registry=self.registry,
        )
        self.requests = Counter(
            "gateway_requests",
            "Completed chat requests",
            ["status", "outcome"],
            registry=self.registry,
        )
        self.attempts = Counter(
            "gateway_attempts",
            "Dispatched attempts",
            ["result"],
            registry=self.registry,
        )
        self.retries = Counter(
            "gateway_retries", "Additional dispatches", registry=self.registry
        )
        self.tokens = Counter(
            "gateway_generated_tokens",
            "Provider-reported output tokens observed on response",
            registry=self.registry,
        )
        self.duration = Histogram(
            "gateway_request_seconds",
            "Chat duration through cleanup",
            buckets=BUCKETS,
            registry=self.registry,
        )
        self.ttft = Histogram(
            "gateway_first_content_seconds",
            "Time to first nonempty SSE text",
            ["stage"],
            buckets=BUCKETS,
            registry=self.registry,
        )
        self.wait = Histogram(
            "gateway_admission_seconds",
            "Wait for local admission",
            buckets=BUCKETS,
            registry=self.registry,
        )
        Gauge("gateway_active", "Active chats", registry=self.registry).set_function(
            lambda: gate.active
        )
        Gauge("gateway_pending", "Queued chats", registry=self.registry).set_function(
            lambda: max(0, len(gate.tasks) - gate.active)
        )
        Gauge(
            "gateway_breaker_open", "Circuit is open or probing", registry=self.registry
        ).set_function(lambda: int(gate.breaker.until is not None))

    @contextmanager
    def span(self, name: str, *, root: bool = False) -> Iterator[trace.Span]:
        with self.tracer.start_as_current_span(
            name,
            context=Context() if root else None,
            record_exception=False,
            set_status_on_exception=False,
        ) as current:
            try:
                yield current
            except BaseException:
                current.set_status(trace.StatusCode.ERROR)
                raise

    def content(self, start: float, stage: str) -> None:
        self.ttft.labels(stage).observe(time.monotonic() - start)
        trace.get_current_span().add_event("first_content." + stage)


@asynccontextmanager
async def monitor(
    settings: Settings, gate: Admission, provider: TracerProvider | None
) -> AsyncIterator[Telemetry]:
    telemetry = Telemetry(settings, gate, provider)
    server = None
    try:
        if settings.metrics_port:
            server, _ = start_http_server(
                settings.metrics_port,
                addr=settings.metrics_host,
                registry=telemetry.registry,
            )
        yield telemetry
    finally:
        if server:
            await asyncio.to_thread(server.shutdown)
            server.server_close()
        if telemetry.provider and provider is None:
            await asyncio.to_thread(telemetry.provider.shutdown)
