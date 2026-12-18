import asyncio
import json
import random
import time
from contextlib import AsyncExitStack, aclosing

import httpx
from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from .accounting import Hold, authorize
from .boundary import error, log
from .cache import ExactCache
from .contracts import Chat, Chunk, Failure
from .control import Admission
from .guardrails import sensitive
from .providers import Provider
from .replicas import ReplicaPool
from .telemetry import Telemetry


async def disconnected(receive: Receive) -> None:
    while (await receive())["type"] != "http.disconnect":
        await asyncio.sleep(0)


class Inference(Response):
    """Own the upstream exchange until the final downstream send."""

    def __init__(self, request: Request, provider: Provider, data: Chat):
        super().__init__()
        self.request, self.provider, self.data = request, provider, data
        self.telemetry: Telemetry = request.app.state.telemetry
        self.gate: Admission = request.app.state.admission
        self.cache: ExactCache | None = request.app.state.cache
        self.cache_key: bytes | None = None
        self.delivered = False
        self.committed = False
        self.writing = False

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        watcher = asyncio.create_task(disconnected(receive))
        work = asyncio.create_task(self.run(scope, receive, send))
        try:
            await asyncio.wait([work, watcher], return_when=asyncio.FIRST_COMPLETED)
            # ASGI may report disconnect immediately after a successful final send.
            if work.done() or self.delivered:
                await work
            else:
                self.request.state.outcome = "client_disconnected"
        finally:
            for task in (work, watcher):
                if not task.done():
                    task.cancel()
            await asyncio.gather(work, watcher, return_exceptions=True)

    async def run(self, scope: Scope, receive: Receive, send: Send) -> None:
        state = self.request.state
        try:
            async with (
                asyncio.timeout_at(state.deadline),
                AsyncExitStack() as local,
            ):
                started = time.monotonic()
                with self.telemetry.span("admission.local"):
                    try:
                        await local.enter_async_context(
                            self.request.app.state.admission.enter()
                        )
                    finally:
                        self.telemetry.wait.observe(time.monotonic() - started)
                settings = self.gate.settings
                if self.cache:
                    with self.telemetry.span("cache.exact"):
                        self.cache_key = self.cache.key(
                            self.data,
                            "local",
                            "public-ping-v1",
                            settings.model,
                            public=self.data.messages[0].content == "ping",
                        )
                        if self.cache_key:
                            cached = self.cache.get(self.cache_key)
                            self.telemetry.cache.labels(
                                "hit" if cached else "miss"
                            ).inc()
                            if cached:
                                response = JSONResponse(
                                    cached.model_dump(exclude_none=True),
                                    headers={"X-Gateway-Cache": "hit"},
                                )
                                self.committed = self.writing = True
                                await response(scope, receive, send)
                                self.delivered = True
                                return
                await self.dispatch(scope, receive, send)
                return
        except Failure as exc:
            status, code = exc.status, exc.code
        except (TimeoutError, httpx.TimeoutException):
            status, code = 504, "deadline_expired"
        except httpx.HTTPError:
            status, code = 503, "provider_unavailable"
        except OSError:
            state.outcome = "client_disconnected"
            return
        state.outcome = code
        if self.committed:
            log.warning(
                json.dumps(
                    {
                        "request_id": state.request_id,
                        "event": "stream_incomplete",
                        "code": code,
                    }
                )
            )
        # Do not let an error or final empty body hang a stalled socket.
        if self.writing:
            return
        try:
            async with asyncio.timeout(0.1):
                if self.committed:
                    await send({"type": "http.response.body", "body": b""})
                else:
                    await error(status, code)(scope, receive, send)
        except (TimeoutError, OSError):
            state.outcome = "error_delivery_failed"

    async def dispatch(self, scope: Scope, receive: Receive, send: Send) -> None:
        state = self.request.state
        loop = asyncio.get_running_loop()
        while True:
            async with AsyncExitStack() as local:
                settings = self.request.app.state.admission.settings
                if self.request.app.state.admission.draining:
                    raise Failure(503, "draining")
                pool: ReplicaPool | None = self.request.app.state.replicas
                if pool:
                    with self.telemetry.span("route.empirical") as span:
                        span.set_attribute("policy.version", pool.policy.version)
                        account = self.request.app.state.accounting
                        remaining = (
                            await account.remaining(state.user)
                            if account
                            else self.data.max_tokens
                        )
                        if remaining < self.data.max_tokens:
                            raise Failure(429, "reservation_denied")
                        name, replica = pool.choose(
                            self.data,
                            settings.model,
                            remaining,
                            (state.deadline - asyncio.get_running_loop().time()) * 1000,
                        )
                        span.set_attribute("deployment.id", name)
                        await local.enter_async_context(replica.gate.enter())
                        self.gate = replica.gate
                        self.provider = replica.provider
                gate = self.gate
                if gate.draining:
                    raise Failure(503, "draining")
                if loop.time() >= state.deadline:
                    raise TimeoutError
                ticket = gate.breaker.start()
                prior = state.attempts
                outcome: bool | None = None
                delay = 0.0
                try:
                    async with AsyncExitStack() as stack:
                        with self.telemetry.span("admission.policy"):
                            hold: Hold = await stack.enter_async_context(
                                authorize(
                                    self.request.app.state.accounting,
                                    state.user,
                                    state.request_id,
                                    self.data.max_tokens,
                                    state.deadline,
                                )
                            )
                        if loop.time() >= state.deadline:
                            raise TimeoutError
                        state.attempts += 1
                        if prior:
                            self.telemetry.retries.inc()
                        with self.telemetry.span("provider.attempt") as attempt:
                            attempt.set_attribute("gateway.attempt", state.attempts)
                            if self.data.stream:
                                await self.stream(send, hold)
                            else:
                                result = await self.provider.complete(self.data)
                                hold.observed_response = True
                                choice = result.choices[0]
                                blocked = settings.screening == "full" and sensitive(
                                    choice.message.content
                                )
                                with self.telemetry.span("usage.settle"):
                                    await hold.confirm(
                                        result.usage,
                                        feedback=settings.feedback_enabled
                                        and not blocked
                                        and choice.finish_reason != "content_filter"
                                        and bool(choice.message.content.strip()),
                                    )
                                if result.usage:
                                    self.telemetry.tokens.inc(
                                        result.usage.completion_tokens
                                    )
                                if blocked:
                                    raise Failure(422, "output_blocked")
                                if self.cache and self.cache_key:
                                    self.cache.put(self.cache_key, result)
                                response = JSONResponse(
                                    result.model_dump(exclude_none=True)
                                )
                                self.committed = True
                                self.writing = True
                                with self.telemetry.span("response.forward"):
                                    await response(scope, receive, send)
                            self.delivered = True
                    outcome = True
                    return
                except (httpx.ConnectError, httpx.ConnectTimeout):
                    outcome = False
                    delay = random.uniform(
                        0, min(0.5, 0.05 * 2 ** (state.attempts - 1))
                    )
                    now = loop.time()
                    if (
                        self.committed
                        or gate.breaker.probing
                        or state.attempts >= gate.settings.max_attempts
                        or now + delay >= state.deadline
                        or gate.breaker.failures + 1 >= gate.settings.breaker_threshold
                        or not gate.budget.take(now)
                    ):
                        raise
                except asyncio.CancelledError:
                    if (
                        state.attempts > prior
                        and not self.writing
                        and loop.time() >= state.deadline
                    ):
                        outcome = False
                    raise
                except httpx.HTTPError:
                    outcome = False
                    raise
                except Failure as exc:
                    if (
                        exc.status >= 500
                        and state.attempts > prior
                        and exc.code != "accounting_unavailable"
                    ):
                        outcome = False
                    raise
                finally:
                    gate.breaker.finish(ticket, outcome)
                    if state.attempts > prior:
                        label = (
                            "success"
                            if outcome
                            else ("failure" if outcome is False else "neutral")
                        )
                        self.telemetry.attempts.labels(label).inc()
                    log.info(
                        json.dumps(
                            {
                                "request_id": state.request_id,
                                "attempt": state.attempts,
                                "success": outcome,
                            }
                        )
                    )
                if gate.breaker.until is not None:
                    raise Failure(503, "circuit_open")
            await asyncio.sleep(delay)

    async def stream(self, send: Send, hold: Hold) -> None:
        usage = None
        seen = False
        rateable = False
        nonempty = False
        start = self.request.state.started
        async with aclosing(self.provider.stream(self.data)) as frames:
            async for frame in frames:
                hold.observed_response = True
                first = False
                if frame == b"data: [DONE]\n\n":
                    with self.telemetry.span("usage.settle"):
                        await hold.confirm(
                            usage,
                            feedback=self.request.app.state.admission.settings.feedback_enabled
                            and rateable,
                        )
                    if usage:
                        self.telemetry.tokens.inc(usage.completion_tokens)
                else:
                    chunk = Chunk.model_validate_json(frame[6:])
                    nonempty = nonempty or bool(
                        (chunk.choices[0].delta.content or "").strip()
                    )
                    first = not seen and bool(chunk.choices[0].delta.content)
                    if first:
                        self.telemetry.content(start, "upstream")
                    if chunk.choices[0].finish_reason:
                        usage = chunk.usage
                        rateable = (
                            nonempty
                            and chunk.choices[0].finish_reason != "content_filter"
                        )
                self.writing = True
                if not self.committed:
                    self.committed = True
                    await send(
                        {
                            "type": "http.response.start",
                            "status": 200,
                            "headers": [
                                (b"content-type", b"text/event-stream"),
                                (b"cache-control", b"no-cache"),
                                (b"x-accel-buffering", b"no"),
                            ],
                        }
                    )
                await send(
                    {"type": "http.response.body", "body": frame, "more_body": True}
                )
                if first:
                    self.telemetry.content(start, "forwarded")
                    seen = True
                self.writing = False
            self.writing = True
            await send({"type": "http.response.body", "body": b""})
