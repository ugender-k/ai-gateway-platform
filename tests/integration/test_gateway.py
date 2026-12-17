import asyncio
import json
import logging
from contextlib import asynccontextmanager

import httpx
import pytest
from openai import AsyncOpenAI
from pydantic import ValidationError

from ai_gateway.config import Settings
from ai_gateway.main import create_app
from services.mock_provider import app as mock

pytestmark = pytest.mark.anyio
KEY = "test-canary-key"
PATH = "/v1/chat/completions"
CHAT = {
    "model": "gateway-default",
    "messages": [{"role": "user", "content": "canary-input"}],
}


@pytest.fixture
def anyio_backend():
    return "asyncio"


@asynccontextmanager
async def gateway(transport=None, **settings):
    app = create_app(
        Settings(key=KEY, **settings), transport or httpx.ASGITransport(app=mock)
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://gateway",
            headers={"Authorization": "Bearer " + KEY},
        ) as client,
    ):
        yield client


async def test_sdk():
    async with gateway() as client:
        sdk = AsyncOpenAI(
            api_key=KEY, base_url="http://gateway/v1", http_client=client, max_retries=0
        )
        models = await sdk.models.list()
        assert [m.id for m in models.data] == ["gateway-default", "mock-text"]
        reply = await sdk.chat.completions.create(**CHAT)
        assert reply.model == "mock-text" and reply.usage.total_tokens == 9
        assert reply.choices[0].message.content == "OK" and reply._request_id


async def test_probes():
    async with gateway() as client:
        client.headers.clear()
        assert (await client.get("/healthz")).status_code == 200
        assert (await client.get("/readyz")).status_code == 200
        assert (await client.get("/v1/models")).status_code == 401


@pytest.mark.parametrize(
    "patch,status",
    [
        ({"stream": "true"}, 400),
        ({"stream": 0}, 400),
        ({"max_tokens": 0}, 400),
        ({"temperature": 3}, 400),
        ({"model": "unknown"}, 404),
        ({"tools": []}, 400),
        ({"messages": []}, 400),
        ({"messages": [{"role": "user", "content": ["image"]}]}, 400),
        ({"max_tokens": True}, 400),
        ({"model": "x" * 1000}, 413),
        ({"n": 2}, 400),
        ({"upstream_url": "http://other"}, 400),
    ],
)
async def test_rejected_before_dispatch(patch, status):
    calls = []
    async with gateway(httpx.MockTransport(calls.append), body_limit=512) as client:
        r = await client.post(PATH, json=CHAT | patch)
        assert (
            r.status_code == status
            and r.json()["error"]["code"]
            and r.headers["x-request-id"]
        )
        assert calls == []


async def test_bad_auth_and_malformed_body():
    calls = []
    async with gateway(httpx.MockTransport(calls.append)) as client:
        a = await client.post(
            PATH, json=CHAT, headers={"authorization": "Bearer wrong"}
        )
        b = await client.post(
            PATH, content=b"{", headers={"content-type": "application/json"}
        )
        assert (a.status_code, b.status_code) == (401, 400)
        assert a.headers["x-request-id"] != b.headers["x-request-id"]
        assert not calls


@pytest.mark.parametrize(
    "mode,status",
    [
        ("ok", 200),
        ("delay", 504),
        ("malformed", 502),
        ("down", 503),
        ("429", 429),
        ("500", 503),
        ("redirect", 502),
        ("mismatch", 502),
    ],
)
async def test_vllm_contract(mode, status, caplog):
    caplog.set_level(logging.INFO)
    calls = []
    closed = []

    async def serve(request):
        calls.append(request)
        if mode == "delay":
            try:
                await asyncio.sleep(2)
            finally:
                closed.append(True)
        if mode == "down":
            raise httpx.ConnectError("canary-upstream")
        if mode == "redirect":
            return httpx.Response(307, headers={"Location": "http://other"})
        if mode == "malformed" or mode.isnumeric():
            return httpx.Response(
                int(mode) if mode.isnumeric() else 200, text="canary-upstream"
            )
        return httpx.Response(
            200,
            json={
                "id": "abc",
                "model": "other" if mode == "mismatch" else "pin",
                "created": 1,
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "message": {"content": "canary-output", "role": "assistant"},
                        "finish_reason": "stop",
                    }
                ],
                "private": "canary-upstream",
            },
        )

    async with gateway(
        httpx.MockTransport(serve),
        provider="vllm",
        model="pin",
        endpoint="https://fixture/v1",
        upstream_key="canary-secret",
        timeout=0.1,
    ) as client:
        r = await client.post(PATH, json=CHAT)
        assert r.status_code == status and r.headers["x-request-id"]
        assert (
            len(calls) == 1
            and str(calls[0].url) == "https://fixture/v1/chat/completions"
        )
        assert json.loads(calls[0].content)["model"] == "pin"
        assert calls[0].headers["authorization"] == "Bearer canary-secret"
        assert "canary-upstream" not in r.text
        assert "canary" not in caplog.text
        if mode == "ok":
            assert "usage" not in r.json() and r.json()["model"] == "pin"
        if mode == "delay":
            assert closed == [True]


@pytest.mark.parametrize(
    "bad",
    [
        {},
        {"key": ""},
        {"key": KEY, "provider": "vllm"},
        {"key": KEY, "endpoint": "https://user:pw@example.org/v1"},
        {"key": KEY, "timeout": 0},
        {"key": KEY, "upstream_key": KEY},
    ],
)
async def test_bad_configuration(bad):
    with pytest.raises(ValidationError):
        Settings.model_validate(bad)


async def test_mock_modes(monkeypatch):
    async with gateway() as client:
        for var, value, expected in [
            ("MOCK_STATUS", "503", 503),
            ("MOCK_MALFORMED", "1", 502),
            ("MOCK_TOKENS", "3", 200),
        ]:
            monkeypatch.setenv(var, value)
            r = await client.post(PATH, json=CHAT | {"model": "mock-text"})
            assert r.status_code == expected
            if expected == 200:
                assert r.json()["usage"]["total_tokens"] == 11
            monkeypatch.delenv(var)


async def test_cancel_releases_attempt():
    started = asyncio.Event()
    closed = asyncio.Event()

    async def serve(request):
        started.set()
        try:
            await asyncio.sleep(20)
        finally:
            closed.set()

    async with gateway(httpx.MockTransport(serve)) as client:
        task = asyncio.create_task(client.post(PATH, json=CHAT))
        await asyncio.wait_for(started.wait(), 1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert closed.is_set()


async def test_chunked_limit():
    async def chunks():
        yield b"{" * 30
        yield b"x" * 30

    calls = []
    async with gateway(httpx.MockTransport(calls.append), body_limit=50) as client:
        r = await client.post(
            PATH, content=chunks(), headers={"content-type": "application/json"}
        )
        assert r.status_code == 413 and calls == []


async def test_startup_from_env(monkeypatch):
    for name in (
        "GATEWAY_KEY",
        "UPSTREAM_URL",
        "UPSTREAM_MODEL",
        "UPSTREAM_KEY",
        "PROVIDER",
        "BODY_LIMIT",
        "REQUEST_TIMEOUT",
    ):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(ValidationError):
        create_app()
    monkeypatch.setenv("GATEWAY_KEY", KEY)
    app = create_app()
    async with app.router.lifespan_context(app):
        provider = app.state.provider
        assert not provider.client.is_closed
    assert provider.client.is_closed and app.state.provider is None


@pytest.mark.parametrize("limit,text,reason", [(1, "O", "length"), (2, "OK", "stop")])
async def test_stream_sdk(limit, text, reason):
    async with gateway() as client:
        sdk = AsyncOpenAI(
            api_key=KEY, base_url="http://gateway/v1", http_client=client, max_retries=0
        )
        stream = await sdk.chat.completions.create(
            **CHAT, stream=True, max_tokens=limit
        )
        chunks = [c async for c in stream]
        assert all(c.model == "mock-text" for c in chunks)
        assert "".join(c.choices[0].delta.content or "" for c in chunks) == text
        assert chunks[-1].choices[0].finish_reason == reason


def frame(content="π", reason=None, model="mock-text"):
    obj = {
        "object": "chat.completion.chunk",
        "model": model,
        "created": 1,
        "id": "fixture",
        "choices": [
            {"index": 0, "delta": {"content": content}, "finish_reason": reason}
        ],
        "private": "canary",
    }
    return ("data: " + json.dumps(obj, ensure_ascii=False) + "\r\n\r\n").encode()


DONE = b"data: [DONE]\n\n"


@pytest.mark.parametrize(
    "wire,status,success",
    [
        (frame() + frame("", "stop") + DONE, 200, True),
        (frame(model="other"), 502, False),
        (b"data: invalid\n\n", 502, False),
        (DONE, 502, False),
        (b"", 502, False),
        (frame() + DONE, 200, False),
        (frame() + b"data: invalid\n\n", 200, False),
        (frame() + frame("", "stop"), 200, False),
        (frame() + frame(model="other"), 200, False),
    ],
)
async def test_stream_wire(wire, status, success):
    calls = []

    class Bytes(httpx.AsyncByteStream):
        async def __aiter__(self):
            for b in wire:
                yield bytes([b])

        async def aclose(self):
            calls.append("close")

    def respond(request):
        calls.append("post")
        assert json.loads(request.content)["model"] == "mock-text"
        return httpx.Response(
            200, headers={"content-type": "text/event-stream"}, stream=Bytes()
        )

    async with gateway(httpx.MockTransport(respond)) as client:
        r = await client.post(PATH, json=CHAT | {"stream": True})
        assert r.status_code == status and r.headers["x-request-id"]
        assert r.content.endswith(DONE) == success
        assert "canary" not in r.text
        if status == 200:
            assert "π" in r.text
        else:
            assert r.json()["error"]["code"]
        assert calls == ["post", "close"]


async def test_incremental_delivery():
    # HTTPX ASGITransport buffers responses. Observe ASGI sends directly.
    first = asyncio.Event()
    sent = []

    class Paused(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield frame()
            await first.wait()
            yield frame("", "stop") + DONE

    def upstream(request):
        return httpx.Response(
            200, headers={"content-type": "text/event-stream"}, stream=Paused()
        )

    app = create_app(Settings(key=KEY), httpx.MockTransport(upstream))

    async def receive():
        if sent:
            await asyncio.Event().wait()
        sent.append(b"")
        return {
            "type": "http.request",
            "body": json.dumps(CHAT | {"stream": True}).encode(),
        }

    async def send(message):
        body = message.get("body", b"")
        sent.append(body)
        if "π".encode() in body:
            first.set()

    scope = {
        "type": "http",
        "method": "POST",
        "path": PATH,
        "query_string": b"",
        "headers": [
            (b"authorization", b"Bearer " + KEY.encode()),
            (b"content-type", b"application/json"),
        ],
    }
    async with app.router.lifespan_context(app):
        await asyncio.wait_for(app(scope, receive, send), 3)
    assert first.is_set() and DONE in sent


@pytest.mark.parametrize("started", [False, True])
async def test_stream_deadline(started, caplog):
    closed = []

    class Slow(httpx.AsyncByteStream):
        async def __aiter__(self):
            if started:
                yield frame()
            await asyncio.sleep(5)

        async def aclose(self):
            closed.append(True)

    def upstream(request):
        return httpx.Response(
            200, headers={"content-type": "text/event-stream"}, stream=Slow()
        )

    async with gateway(httpx.MockTransport(upstream), timeout=0.1) as client:
        r = await client.post(PATH, json=CHAT | {"stream": True})
        if started:
            assert r.status_code == 200 and DONE not in r.content
            assert (
                "stream_incomplete" in caplog.text
                and r.headers["x-request-id"] in caplog.text
            )
        else:
            assert r.status_code == 504
        assert closed == [True]


@pytest.mark.parametrize("status,expected", [(200, 502), (429, 429), (500, 503)])
async def test_stream_initial_error(status, expected):
    def upstream(request):
        return httpx.Response(status, text="private message")

    async with gateway(httpx.MockTransport(upstream)) as client:
        r = await client.post(PATH, json=CHAT | {"stream": True})
        assert r.status_code == expected and "private message" not in r.text


@pytest.mark.parametrize("mode", ["before", "after", "blocked", "final"])
async def test_client_loss(mode):
    signal = asyncio.Event()
    closed = []
    sent = []

    class Body(httpx.AsyncByteStream):
        async def __aiter__(self):
            if mode == "before":
                signal.set()
                await asyncio.Event().wait()
            yield frame()
            if mode == "final":
                yield frame("", "stop") + DONE
            else:
                await asyncio.Event().wait()

        async def aclose(self):
            closed.append(True)

    def serve(request):
        return httpx.Response(
            200, headers={"content-type": "text/event-stream"}, stream=Body()
        )

    app = create_app(Settings(key=KEY, timeout=0.15), httpx.MockTransport(serve))
    body = [json.dumps(CHAT | {"stream": True}).encode()]

    async def receive():
        if body:
            return {"type": "http.request", "body": body.pop()}
        await signal.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        if message["type"] == "http.response.body":
            if mode == "blocked":
                await asyncio.Event().wait()
            if mode == "final" and message["body"] == DONE:
                signal.set()
                await asyncio.Event().wait()
            sent.append(message["body"])
            if mode == "after":
                signal.set()

    scope = {
        "type": "http",
        "method": "POST",
        "path": PATH,
        "query_string": b"",
        "headers": [
            (b"authorization", b"Bearer " + KEY.encode()),
            (b"content-type", b"application/json"),
        ],
    }
    async with app.router.lifespan_context(app):
        await asyncio.wait_for(app(scope, receive, send), 1)
    assert closed == [True] and DONE not in sent
    assert scope["state"]["outcome"] == (
        "deadline_expired" if mode == "blocked" else "client_disconnected"
    )


async def test_saturation_recovery():
    started = asyncio.Event()
    resume = asyncio.Event()
    calls = []

    async def serve(request):
        calls.append(1)
        started.set()
        await resume.wait()
        return httpx.Response(429)

    async with gateway(
        httpx.MockTransport(serve), max_active=1, max_pending=1
    ) as client:

        async def post():
            return await client.post(PATH, json=CHAT)

        first = asyncio.create_task(post())
        await asyncio.wait_for(started.wait(), 1)
        queued = asyncio.create_task(post())
        await asyncio.sleep(0)
        response = await asyncio.wait_for(post(), 1)
        assert response.json()["error"]["code"] == "overloaded" and len(calls) == 1
        queued.cancel()
        with pytest.raises(asyncio.CancelledError):
            await queued
        resume.set()
        assert (await first).status_code == 429
        assert (await post()).status_code == 429 and len(calls) == 2


@pytest.mark.parametrize("stream", [True, False])
async def test_safe_retry(stream):
    calls = []

    async def serve(request):
        calls.append(1)
        if len(calls) == 1:
            raise httpx.ConnectError("failed")
        return await httpx.ASGITransport(app=mock).handle_async_request(request)

    async with gateway(httpx.MockTransport(serve), max_attempts=3) as client:
        r = await client.post(PATH, json=CHAT | {"stream": stream})
        assert r.status_code == 200 and len(calls) == 2
        if stream:
            assert r.content.endswith(DONE)


@pytest.mark.parametrize("exc", [httpx.ReadTimeout, httpx.WriteError, httpx.ReadError])
async def test_no_retry_uncertain(exc):
    calls = []

    def serve(request):
        calls.append(1)
        raise exc("unknown")

    async with gateway(httpx.MockTransport(serve), max_attempts=4) as client:
        r = await client.post(PATH, json=CHAT)
        assert r.status_code in {503, 504} and calls == [1]


async def test_retry_budget_and_open():
    calls = []

    def serve(request):
        calls.append(1)
        raise httpx.ConnectError("down")

    async with gateway(
        httpx.MockTransport(serve), max_attempts=4, retry_budget=1, breaker_threshold=3
    ) as client:
        assert (await client.post(PATH, json=CHAT)).status_code == 503
        assert len(calls) == 2
        await client.post(PATH, json=CHAT)
        r = await client.post(PATH, json=CHAT)
        assert len(calls) == 3 and r.json()["error"]["code"] == "circuit_open"
