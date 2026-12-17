"""Direct ASGI boundary so response delivery remains inside the request lifetime."""

import asyncio
import json
import logging
import secrets
import time
import uuid
from collections import Counter

from fastapi import Request
from fastapi.responses import JSONResponse
from opentelemetry import trace
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .config import Settings
from .contracts import Failure
from .telemetry import Telemetry

log = logging.getLogger("uvicorn.error")


def error(status: int, code: str) -> JSONResponse:
    kind = "invalid_request_error" if status < 500 else "server_error"
    return JSONResponse(
        {
            "error": {
                "message": code.replace("_", " "),
                "type": kind,
                "code": code,
                "param": None,
            }
        },
        status_code=status,
        headers={"WWW-Authenticate": "Bearer"} if status == 401 else None,
    )


class Boundary:
    def __init__(self, app: ASGIApp, settings: Settings, counts: Counter[int]):
        self.app, self.settings, self.counts = app, settings, counts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if scope["path"] != "/v1/chat/completions":
            await self.handle(scope, receive, send, None)
            return
        telemetry: Telemetry = scope["app"].state.telemetry
        with telemetry.span("gateway.chat", root=True) as span:
            await self.handle(scope, receive, send, span)

    async def handle(
        self, scope: Scope, receive: Receive, send: Send, span: trace.Span | None
    ) -> None:
        request = Request(scope)
        state = request.state
        start = time.monotonic()
        state.started = start
        trace_id = span.get_span_context().trace_id if span else 0
        state.request_id = f"{trace_id:032x}" if trace_id else uuid.uuid4().hex
        state.deadline = asyncio.get_running_loop().time() + self.settings.timeout
        state.attempts = 0
        state.outcome = "complete"
        status = 0

        async def deliver(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message.setdefault("headers", []).append(
                    (b"x-request-id", state.request_id.encode())
                )
            await send(message)

        try:
            if scope["path"] not in {"/healthz", "/readyz"}:
                auth = request.headers.getlist("authorization")
                scheme, _, key = (
                    auth[0].partition(" ") if len(auth) == 1 else ("", "", "")
                )
                account = request.app.state.accounting
                state.user = None
                if scheme.lower() != "bearer" or not key:
                    await error(401, "invalid_api_key")(scope, receive, deliver)
                    return
                if account is not None:
                    try:
                        async with asyncio.timeout_at(state.deadline):
                            state.user = await account.authenticate(
                                key, self.settings.model
                            )
                    except Failure as exc:
                        await error(exc.status, exc.code)(scope, receive, deliver)
                        return
                    except TimeoutError:
                        await error(503, "accounting_unavailable")(
                            scope, receive, deliver
                        )
                        return
                elif self.settings.key is None or not secrets.compare_digest(
                    key.encode(), self.settings.key.get_secret_value().encode()
                ):
                    await error(401, "invalid_api_key")(scope, receive, deliver)
                    return
            await self.app(scope, receive, deliver)
        except asyncio.CancelledError:
            state.outcome = "cancelled"
            raise
        except Exception:
            if status:
                state.outcome = "interrupted"
                raise
            await error(500, "internal_error")(scope, receive, deliver)
        finally:
            if span is not None:
                telemetry = request.app.state.telemetry
                outcome = state.outcome
                if outcome == "complete" and status >= 400:
                    outcome = "rejected" if status < 500 else "failed"
                telemetry.requests.labels(str(status), outcome).inc()
                telemetry.duration.observe(time.monotonic() - start)
                span.set_attributes(
                    {
                        "http.response.status_code": status,
                        "gateway.outcome": outcome,
                        "gateway.attempts": state.attempts,
                        "gateway.provider": self.settings.provider,
                    }
                )
                if outcome != "complete":
                    span.set_status(trace.StatusCode.ERROR)
            self.counts[status] += 1
            log.info(
                json.dumps(
                    {
                        "request_id": state.request_id,
                        "status": status,
                        "status_count": self.counts[status],
                        "provider": self.settings.provider,
                        "attempts": state.attempts,
                        "outcome": state.outcome,
                        "duration_ms": round((time.monotonic() - start) * 1000, 3),
                    }
                )
            )
