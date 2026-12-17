from dataclasses import replace

import httpx
import pytest

from ai_gateway.cache import ExactCache
from ai_gateway.config import Settings
from ai_gateway.contracts import Chat, Completion
from ai_gateway.control import Admission
from ai_gateway.main import create_app
from ai_gateway.replicas import Replica, ReplicaPool
from ai_gateway.routing import Candidate, Evidence, Policy, RequestFacts, select
from services.mock_provider import app as mock
from tests.integration.test_gateway import CHAT, KEY, PATH

P = Policy("policy", 50, 0.8, 0.95, 200, 300, 10)
X = RequestFacts(1000, 10, 10, stream=True)
E = Evidence(100, 980, 2, 0.85, 0.97, 170, "v1")
D = Candidate("a", "mock-text", "v1", 100, 90, 999, 1, E)


@pytest.mark.parametrize(
    "field,value,reason",
    [
        ("permitted", False, "unauthorized"),
        ("streaming", False, "capability"),
        ("private", False, "privacy"),
        ("input_tokens", 91, "context"),
        ("health_at", 800, "health"),
        ("health_at", 1001, "health"),
        ("healthy", False, "health"),
        ("free", 0, "capacity"),
        ("evidence", None, "evidence"),
        ("revision", "v2", "evidence"),
        ("evidence", replace(E, samples=1), "evidence"),
        ("evidence", replace(E, measured_at=0), "stale"),
        ("evidence", replace(E, quality_lower=0.7), "quality"),
        ("evidence", replace(E, reliability_lower=0.9), "reliability"),
        ("evidence", replace(E, p95_upper_ms=201), "latency"),
    ],
)
def test_exclusion(field, value, reason):
    decision = select(P, X, (replace(D, **{field: value}),))
    assert decision.selected is None and decision.exclusions == {"a": reason}


def test_order_and_infeasibility():
    b = replace(D, deployment="b")
    assert select(P, X, (b, D)).selected == select(P, X, (D, b)).selected == "a"
    assert (
        select(P, X, (D, replace(b, evidence=replace(E, p95_upper_ms=130)))).selected
        == "b"
    )
    assert (
        select(
            P, X, (D, replace(b, evidence=replace(E, gpu_ms=1, p95_upper_ms=199)))
        ).selected
        == "b"
    )
    assert select(P, replace(X, remaining=9), (D,)).exclusions["a"] == "budget"
    assert select(P, replace(X, pin="other"), (D,)).exclusions["a"] == "pin"
    assert select(P, X, ()).selected is None
    with pytest.raises(ValueError):
        select(P, X, (D, D))
    with pytest.raises(ValueError):
        replace(E, gpu_ms=float("nan"))


def test_cache_isolation_and_expiry():
    now = 10
    cache = ExactCache(1, 5, lambda: now)
    chat = Chat.model_validate(CHAT | {"temperature": 0})

    def key(c=chat, tenant="t", policy="p", revision="r", public=True):
        return cache.key(c, tenant, policy, revision, public=public)

    original = key()
    assert original and all(
        k != original
        for k in [
            key(tenant="b"),
            key(policy="v2"),
            key(revision="x"),
            key(chat.model_copy(update={"max_tokens": 3})),
        ]
    )
    assert not key(public=False) and not key(
        chat.model_copy(update={"temperature": 0.5})
    )
    assert not key(chat.model_copy(update={"stream": True}))
    result = Completion.model_validate(
        {
            "id": "x",
            "created": 1,
            "model": "m",
            "object": "chat.completion",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "ok"},
                    "finish_reason": "stop",
                }
            ],
        }
    )
    cache.put(original, result)
    assert cache.get(original) == result
    now += 5
    assert cache.get(original) is None
    cache.put(original, result)
    cache.put(key(tenant="b"), result)
    assert cache.get(original) is None


@pytest.mark.anyio
async def test_public_ping_cache():
    calls = []

    async def serve(request):
        calls.append(1)
        return await httpx.ASGITransport(app=mock).handle_async_request(request)

    app = create_app(
        Settings(key=KEY, mock_cache_entries=3), httpx.MockTransport(serve)
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            headers={"Authorization": "Bearer " + KEY},
        ) as client,
    ):
        payload = CHAT | {
            "temperature": 0,
            "messages": [{"role": "user", "content": "ping"}],
        }
        a = await client.post(PATH, json=payload)
        b = await client.post(PATH, json=payload)
        assert (
            b.headers["x-gateway-cache"] == "hit"
            and a.headers["x-request-id"] != b.headers["x-request-id"]
        )
        assert (
            await client.post(
                PATH, json=payload, headers={"Authorization": "Bearer no"}
            )
        ).status_code == 401
        for _ in range(2):
            await client.post(PATH, json=CHAT | {"temperature": 0})
        assert len(calls) == 3


@pytest.mark.anyio
@pytest.mark.parametrize("retry", [False, True])
async def test_replica_route(retry):
    from ai_gateway.providers import OpenAICompatible

    settings = Settings(key=KEY, max_attempts=2)
    calls = []

    def target(client):
        return Replica(
            D.model,
            D.revision,
            OpenAICompatible(client, settings),
            Admission(settings),
        )

    def transport(name):
        async def respond(request):
            calls.append(name)
            if retry and len(calls) == 1:
                rows[1] = replace(rows[1], healthy=False)
                raise httpx.ConnectError("simulated")
            return await httpx.ASGITransport(app=mock).handle_async_request(request)

        return httpx.MockTransport(respond)

    rows = [D, replace(D, deployment="b", evidence=replace(E, gpu_ms=1))]
    async with (
        httpx.AsyncClient(transport=transport("a")) as a,
        httpx.AsyncClient(transport=transport("b")) as b,
    ):
        pool = ReplicaPool(
            P,
            {"a": target(a), "b": target(b)},
            lambda _: tuple(rows),
            lambda: 1000,
        )
        app = create_app(settings, replicas=pool)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
                headers={"Authorization": "Bearer " + KEY},
            ) as client,
        ):
            assert (
                await client.post(PATH, json=CHAT | {"max_tokens": 10})
            ).status_code == 200
            rows[1] = replace(rows[1], healthy=False)
            assert (
                await client.post(PATH, json=CHAT | {"max_tokens": 10})
            ).status_code == 200
            rows.clear()
            r = await client.post(PATH, json=CHAT | {"max_tokens": 10})
            assert (
                r.status_code == 503
                and r.json()["error"]["code"] == "no_feasible_deployment"
            )
            assert calls == (["b", "a", "a"] if retry else ["b", "a"])
