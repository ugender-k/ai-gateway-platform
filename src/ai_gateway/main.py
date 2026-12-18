import asyncio
from collections import Counter
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from opentelemetry.sdk.trace import TracerProvider
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException
from starlette.requests import ClientDisconnect

from .accounting import Accounting, stores
from .boundary import Boundary, error
from .cache import ExactCache
from .config import Settings
from .contracts import Chat, Failure, Feedback
from .control import Admission
from .execution import Inference
from .guardrails import screen_input
from .providers import OpenAICompatible, Provider
from .replicas import ReplicaPool
from .telemetry import monitor


async def read_body(request: Request, limit: int) -> bytearray:
    if (
        request.headers.get("content-type", "").split(";")[0].strip().lower()
        != "application/json"
    ):
        raise Failure(400, "expected_json")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > limit:
            raise Failure(413, "body_too_large")
        body.extend(chunk)
    return body


async def read_chat(request: Request, limit: int) -> Chat:
    body = await read_body(request, limit)
    try:
        return Chat.model_validate_json(body)
    except ValidationError:
        raise Failure(400, "invalid_request") from None


def create_app(
    config: Settings | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    accounting: Accounting | None = None,
    tracer_provider: TracerProvider | None = None,
    replicas: ReplicaPool | None = None,
) -> FastAPI:
    settings = config or Settings.load()
    counts: Counter[int] = Counter()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        gate = Admission(settings)
        async with (
            monitor(settings, gate, tracer_provider) as telemetry,
            stores(settings) as shared,
            httpx.AsyncClient(
                transport=transport,
                trust_env=False,
                timeout=settings.timeout,
                limits=httpx.Limits(max_connections=64, max_keepalive_connections=16),
            ) as client,
        ):
            app.state.accounting = accounting or shared
            app.state.replicas = replicas
            app.state.cache = (
                ExactCache(settings.mock_cache_entries)
                if (
                    settings.mock_cache_entries
                    and settings.provider == "mock"
                    and app.state.accounting is None
                    and replicas is None
                )
                else None
            )
            app.state.admission = gate
            app.state.telemetry = telemetry
            app.state.provider = OpenAICompatible(client, settings)
            try:
                yield
            finally:
                await app.state.admission.drain()
                app.state.provider = None

    app = FastAPI(
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        redirect_slashes=False,
    )
    app.state.provider = None
    app.state.counts = counts

    app.add_middleware(Boundary, settings=settings, counts=counts)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> Response:
        return error(exc.status_code, "http_error")

    @app.get("/healthz")
    async def health() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/readyz")
    async def ready() -> Response:
        return (
            JSONResponse({"ready": True})
            if app.state.provider and not app.state.admission.draining
            else error(503, "not_ready")
        )

    @app.get("/v1/models")
    async def models() -> dict[str, object]:
        return {
            "object": "list",
            "data": [
                {"id": name, "object": "model", "created": 0, "owned_by": "gateway"}
                for name in settings.ids
            ],
        }

    @app.post("/v1/feedback")
    async def feedback(request: Request) -> Response:
        account: Accounting | None = app.state.accounting
        if not settings.feedback_enabled or account is None:
            return error(404, "feedback_disabled")
        try:
            async with asyncio.timeout_at(request.state.deadline):
                data = Feedback.model_validate_json(
                    await read_body(request, min(settings.body_limit, 1024))
                )
                await account.ledger.rate(
                    request.state.user.tenant, data.request_id, data.rating
                )
                return Response(status_code=204)
        except ValidationError:
            return error(400, "invalid_feedback")
        except Failure as exc:
            return error(exc.status, exc.code)
        except ClientDisconnect:
            return error(400, "client_disconnected")
        except (OSError, TimeoutError, SQLAlchemyError):
            return error(503, "feedback_unavailable")

    @app.post("/v1/chat/completions")
    async def chat(request: Request) -> Response:
        try:
            async with asyncio.timeout_at(request.state.deadline):
                data = await read_chat(request, settings.body_limit)
                with app.state.telemetry.span("route.alias"):
                    if data.model not in settings.ids:
                        raise Failure(404, "model_not_found")
                screen_input(data, settings.screening)
                provider: Provider | None = app.state.provider
                if not provider:
                    raise Failure(503, "not_ready")
                return Inference(request, provider, data)
        except Failure as exc:
            return error(exc.status, exc.code)
        except (TimeoutError, httpx.TimeoutException):
            return error(504, "deadline_expired")
        except httpx.HTTPError:
            return error(503, "provider_unavailable")
        except ClientDisconnect:
            return error(400, "client_disconnected")

    return app
