from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from typing import Protocol

import httpx
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from pydantic import ValidationError

from .config import Settings
from .contracts import Chat, Chunk, Completion, Failure


class Provider(Protocol):
    def stream(self, chat: Chat) -> AsyncGenerator[bytes, None]: ...
    async def complete(self, chat: Chat) -> Completion: ...


class OpenAICompatible:
    """Single-attempt text adapter shared by the mock and vLLM."""

    def __init__(self, client: httpx.AsyncClient, settings: Settings):
        self.client = client
        self.settings = settings

    @asynccontextmanager
    async def _post(self, chat: Chat) -> AsyncIterator[httpx.Response]:
        payload = chat.model_dump(exclude_none=True)
        payload["model"] = self.settings.model
        url = str(self.settings.endpoint).rstrip("/") + "/chat/completions"
        headers: dict[str, str] = {}
        if self.settings.provider == "mock" and self.settings.trace_endpoint:
            TraceContextTextMapPropagator().inject(headers)
        if self.settings.upstream_key:
            headers["Authorization"] = (
                "Bearer " + self.settings.upstream_key.get_secret_value()
            )
        async with self.client.stream(
            "POST", url, json=payload, headers=headers
        ) as response:
            if response.status_code == 429:
                raise Failure(429, "provider_throttled")
            if response.status_code >= 500:
                raise Failure(503, "provider_unavailable")
            if response.status_code != 200:
                raise Failure(502, "provider_rejected")
            yield response

    async def complete(self, chat: Chat) -> Completion:
        async with self._post(chat) as response:
            body = bytearray()
            async for chunk in response.aiter_bytes():
                if len(body) + len(chunk) > 4194304:
                    raise Failure(502, "invalid_provider_response")
                body.extend(chunk)
        try:
            result = Completion.model_validate_json(body, strict=True)
        except ValidationError:
            raise Failure(502, "invalid_provider_response") from None
        if result.model != self.settings.model:
            raise Failure(502, "unexpected_provider_model")
        return result

    async def stream(self, chat: Chat) -> AsyncGenerator[bytes, None]:
        async with self._post(chat) as response:
            mime = response.headers.get("content-type", "").partition(";")[0]
            if mime.strip().lower() != "text/event-stream":
                raise Failure(502, "invalid_provider_response")
            finished = False
            stream_id = None
            async for data in events(response):
                if data == "[DONE]" and finished:
                    yield b"data: [DONE]\n\n"
                    return
                if finished:
                    raise Failure(502, "invalid_provider_response")
                try:
                    chunk = Chunk.model_validate_json(data, strict=True)
                except ValidationError:
                    raise Failure(502, "invalid_provider_response") from None
                if chunk.model != self.settings.model:
                    raise Failure(502, "unexpected_provider_model")
                if stream_id is not None and chunk.id != stream_id:
                    raise Failure(502, "invalid_provider_response")
                stream_id = chunk.id
                finished = chunk.choices[0].finish_reason is not None
                yield (
                    b"data: "
                    + chunk.model_dump_json(exclude_none=True).encode()
                    + b"\n\n"
                )
        raise Failure(502, "incomplete_stream")


async def events(response: httpx.Response) -> AsyncIterator[str]:
    """Bound total decoded bytes across LF or CRLF frames."""
    total = 0
    pending = bytearray()
    fields: list[bytes] = []
    async for block in response.aiter_bytes():
        total += len(block)
        if total > 4194304:
            raise Failure(502, "invalid_provider_response")
        parts = block.split(b"\n")
        pending.extend(parts[0])
        if len(parts) == 1:
            continue
        parts[0] = bytes(pending)
        pending = bytearray(parts.pop())
        for raw in parts:
            line = raw.removesuffix(b"\r")
            if line.startswith(b"data:"):
                fields.append(line[5:].removeprefix(b" "))
            elif not line and fields:
                try:
                    yield b"\n".join(fields).decode("utf-8")
                except UnicodeDecodeError:
                    raise Failure(502, "invalid_provider_response") from None
                fields.clear()
