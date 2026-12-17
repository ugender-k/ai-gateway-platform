"""Independent OpenAI wire fixture. Only the operator controls fault modes."""

import asyncio
import json
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from opentelemetry import trace
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ai_gateway.telemetry import exporting_provider


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    endpoint = os.getenv("MOCK_TRACE_ENDPOINT")
    provider = exporting_provider("gateway-mock", endpoint) if endpoint else None
    app.state.tracer = provider.get_tracer("mock") if provider else None
    try:
        yield
    finally:
        if provider:
            await asyncio.to_thread(provider.shutdown)


class MockTracing:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        tracer = getattr(scope["app"].state, "tracer", None)
        if not tracer or scope.get("path") != "/v1/chat/completions":
            await self.app(scope, receive, send)
            return
        context = TraceContextTextMapPropagator().extract(
            {"traceparent": Request(scope).headers.get("traceparent", "")}
        )
        with tracer.start_as_current_span(
            "mock.generate",
            context=context,
            record_exception=False,
            set_status_on_exception=False,
        ) as span:

            async def deliver(message: Message) -> None:
                if message["type"] == "http.response.start":
                    span.set_attribute("http.response.status_code", message["status"])
                    if message["status"] >= 400:
                        span.set_status(trace.StatusCode.ERROR)
                await send(message)

            await self.app(scope, receive, deliver)


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.add_middleware(MockTracing)


@app.get("/healthz")
async def health() -> dict[str, bool]:
    return {"ok": True}


@app.post("/v1/chat/completions")
async def complete(request: Request) -> Response:
    body = await request.json()
    await asyncio.sleep(float(os.getenv("MOCK_DELAY_MS", "0")) / 1000)
    status = int(os.getenv("MOCK_STATUS", "200"))
    if status != 200:
        return Response(status_code=status)
    if os.getenv("MOCK_MALFORMED") == "1":
        return Response("invalid")
    if body.get("stream"):
        return StreamingResponse(
            generate(body["model"], body["max_tokens"]), media_type="text/event-stream"
        )
    tokens = min(int(os.getenv("MOCK_TOKENS", "1")), body["max_tokens"])
    return JSONResponse(
        {
            "id": "chatcmpl-mock",
            "created": 1700000000,
            "object": "chat.completion",
            "model": body["model"],
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "OK"},
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": 8,
                "completion_tokens": tokens,
                "total_tokens": 8 + tokens,
            },
        }
    )


async def generate(model: str, limit: int) -> AsyncIterator[bytes]:
    delay = float(os.getenv("MOCK_CHUNK_DELAY_MS", "0")) / 1000
    for i, text in enumerate(["O", "K"][:limit] + [""]):
        if i:
            await asyncio.sleep(delay)
        delta = {"content": text} if text else {}
        if not i:
            delta["role"] = "assistant"
        reason = None if text else ("length" if limit == 1 else "stop")
        event = {
            "id": "chatcmpl-mock",
            "created": 1700000000,
            "object": "chat.completion.chunk",
            "model": model,
            "choices": [{"index": 0, "delta": delta, "finish_reason": reason}],
        }
        if reason:
            count = min(limit, 2)
            event["usage"] = {
                "prompt_tokens": 8,
                "completion_tokens": count,
                "total_tokens": 8 + count,
            }
        yield f"data: {json.dumps(event)}\n\n".encode()
    yield b"data: [DONE]\n\n"
