import httpx
import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from prometheus_client import generate_latest

from ai_gateway.config import Settings
from ai_gateway.main import create_app
from services.mock_provider import app as mock
from tests.integration.test_gateway import CHAT, KEY, PATH, frame


@pytest.mark.anyio
async def test_trace_and_metrics_reconcile(caplog):
    exporter = InMemorySpanExporter()
    provider = TracerProvider(shutdown_on_exit=False)
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    calls = []

    async def upstream(request):
        calls.append(1)
        if len(calls) == 1:
            raise httpx.ConnectError("private-exception")
        if len(calls) == 4:
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=frame("private-output"),
            )
        return await httpx.ASGITransport(app=mock).handle_async_request(request)

    app = create_app(
        Settings(key=KEY, max_attempts=2),
        httpx.MockTransport(upstream),
        tracer_provider=provider,
    )
    try:
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://gateway"
            ) as client,
        ):
            await client.get("/healthz")
            assert (await client.post(PATH, json=CHAT)).status_code == 401
            client.headers.update(
                {"Authorization": "Bearer " + KEY, "X-Private": "header-canary"}
            )
            a = await client.post(PATH, json=CHAT)
            b = await client.post(PATH, json=CHAT | {"stream": True})
            c = await client.post(PATH, json=CHAT | {"stream": True})
            assert a.status_code == b.status_code == c.status_code == 200
            assert b"[DONE]" not in c.content
            reg = app.state.telemetry.registry
            sample = reg.get_sample_value
            assert sample("gateway_request_seconds_count") == 4
            assert (
                sample(
                    "gateway_requests_total", {"status": "200", "outcome": "complete"}
                )
                == 2
            )
            assert (
                sample(
                    "gateway_requests_total",
                    {"status": "200", "outcome": "incomplete_stream"},
                )
                == 1
            )
            assert sample("gateway_retries_total") == 1
            assert sample("gateway_attempts_total", {"result": "failure"}) == 2
            assert sample("gateway_attempts_total", {"result": "success"}) == 2
            assert sample("gateway_generated_tokens_total") == 3
            assert (
                sample("gateway_first_content_seconds_count", {"stage": "forwarded"})
                == 2
            )
            assert sample("gateway_active") == sample("gateway_pending") == 0
            spans = exporter.get_finished_spans()
            assert len([s for s in spans if s.name == "gateway.chat"]) == 4
            failure = [
                s
                for s in spans
                if s.context.trace_id == int(c.headers["x-request-id"], 16)
            ]
            assert failure[-1].name == "gateway.chat" and not failure[-1].status.is_ok
            assert any(
                s.name == "provider.attempt" and not s.status.is_ok for s in failure
            )
            metrics = generate_latest(reg).decode()
            assert c.headers["x-request-id"] not in metrics
            sinks = metrics + caplog.text + "".join(s.to_json() for s in spans)
            for secret in [
                KEY,
                "canary-input",
                "private-output",
                "private-exception",
                "header-canary",
            ]:
                assert secret not in sinks
    finally:
        provider.shutdown()


@pytest.mark.anyio
async def test_role_only_is_not_content():
    def respond(request):
        import json

        def event(delta, finish):
            obj = json.loads(frame()[6:])
            obj["choices"][0].update(delta=delta, finish_reason=finish)
            return "data: " + json.dumps(obj) + "\n\n"

        data = (
            event({"role": "assistant"}, None) + event({}, "stop") + "data: [DONE]\n\n"
        )
        return httpx.Response(
            200, headers={"content-type": "text/event-stream"}, content=data
        )

    app = create_app(Settings(key=KEY), httpx.MockTransport(respond))
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://gateway"
        ) as client,
    ):
        r = await client.post(
            PATH,
            json=CHAT | {"stream": True},
            headers={"Authorization": "Bearer " + KEY},
        )
        assert r.status_code == 200 and "[DONE]" in r.text
        assert (
            app.state.telemetry.registry.get_sample_value(
                "gateway_first_content_seconds_count", {"stage": "forwarded"}
            )
            is None
        )
