"""Standalone POSIX smoke test. Replace only TCP dialing with a connected socket pair."""

import asyncio
import json
import os
import socket
import sys
from time import perf_counter


async def child():
    import uvicorn
    from uvicorn.protocols.http.h11_impl import H11Protocol

    cfg = uvicorn.Config("services.mock_provider:app", access_log=False)
    cfg.load()
    state = uvicorn.Server(cfg).server_state
    transport, _ = await asyncio.get_running_loop().connect_accepted_socket(
        lambda: H11Protocol(cfg, state, {}), socket.socket(fileno=int(sys.argv[1]))
    )
    while not transport.is_closing():
        await asyncio.sleep(0.02)


async def parent():
    import httpx
    from anyio.abc import UNIXSocketStream
    from httpcore._backends.anyio import AnyIOBackend, AnyIOStream
    from openai import AsyncOpenAI

    from ai_gateway.config import Settings
    from ai_gateway.main import create_app

    a, b = socket.socketpair()
    p = await asyncio.create_subprocess_exec(
        sys.executable,
        __file__,
        str(b.fileno()),
        pass_fds=[b.fileno()],
        env={**os.environ, "MOCK_CHUNK_DELAY_MS": "100"},
    )
    b.close()
    calls = []

    async def connect(self, *args, **kwargs):
        calls.append(True)
        return AnyIOStream(await UNIXSocketStream.from_socket(a))

    AnyIOBackend.connect_tcp = connect
    app = create_app(Settings(key="fixture", timeout=6))
    try:
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as client,
        ):
            sdk = AsyncOpenAI(
                http_client=client,
                api_key="fixture",
                base_url="http://gateway/v1",
                max_retries=0,
            )
            for i in range(2):
                r = await sdk.chat.completions.create(
                    model="gateway-default",
                    messages=[{"role": "user", "content": "ping"}],
                )
                assert r.choices[0].message.content == "OK"
            await measure(app)
            assert len(calls) == 1
            print(
                "2 SDK calls and 1 stream via ASGI gateway to separate Uvicorn mock process over 1 HTTP connection"
            )
    finally:
        a.close()
        assert await asyncio.wait_for(p.wait(), 5) == 0


async def measure(app):
    # Record gateway ASGI send times without HTTPX ASGITransport buffering.
    start = perf_counter()
    events = []
    received = False

    async def receive():
        nonlocal received
        if received:
            await asyncio.Event().wait()
        received = True
        body = {
            "model": "gateway-default",
            "stream": True,
            "messages": [{"role": "user", "content": "ping"}],
        }
        return {"type": "http.request", "body": json.dumps(body).encode()}

    async def send(message):
        if message.get("body"):
            events.append((round((perf_counter() - start) * 1000, 2), message["body"]))

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/v1/chat/completions",
        "query_string": b"",
        "headers": [
            (b"authorization", b"Bearer fixture"),
            (b"content-type", b"application/json"),
        ],
    }
    await asyncio.wait_for(app(scope, receive, send), 8)
    assert len(events) == 4 and events[-1][1] == b"data: [DONE]\n\n"
    assert [
        json.loads(body[6:])["choices"][0]["delta"].get("content")
        for _, body in events[:-1]
    ] == ["O", "K", None]
    print("ASGI O, K, stop, DONE (ms)", [t for t, _ in events])


if __name__ == "__main__":
    asyncio.run(child() if len(sys.argv) > 1 else parent())
