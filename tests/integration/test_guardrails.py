import asyncio
from contextlib import asynccontextmanager
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text

from ai_gateway.accounting import Accounting
from ai_gateway.config import Settings
from ai_gateway.main import create_app
from services.mock_provider import app as mock
from tests.integration.test_ledger import CHAT, PATH, RedisFixture, balances, seed

pytestmark = pytest.mark.anyio
RATE = "/v1/feedback"


@asynccontextmanager
async def session(ledger, mode="input", enabled=True, output=None):
    key, user = await seed(ledger, 100)
    quota = RedisFixture("ok")

    async def serve(request):
        response = await httpx.ASGITransport(app=mock).handle_async_request(request)
        if output is None:
            return response
        await response.aread()
        obj = response.json()
        obj["choices"][0]["message"]["content"] = output
        return httpx.Response(200, json=obj)

    app = create_app(
        Settings(key="fixture", screening=mode, feedback_enabled=enabled),
        httpx.MockTransport(serve),
        Accounting(ledger, quota),
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            headers={"Authorization": "Bearer " + key},
        ) as client,
    ):
        yield client, user, quota


@pytest.mark.parametrize(
    "value",
    [
        "private@example.org",
        "person＠example.org",
        "Bearer example-token-value",
        "-----BEGIN PRIVATE KEY-----",
    ],
)
async def test_input_rejection_precedes_admission(ledger, value, caplog):
    async with session(ledger) as (client, user, quota):
        payload = CHAT | {
            "messages": [{"role": "system", "content": value}, *CHAT["messages"]]
        }
        r = await client.post(PATH, json=payload)
        assert r.status_code == 400 and r.json()["error"]["code"] == "input_blocked"
        assert value not in r.text + caplog.text
        assert not quota.commands and await balances(ledger, user) == (0, 0)


async def test_output_guard_settles_and_suppresses(ledger, caplog):
    canary = "secret@example.org"
    async with session(ledger, "full", output=canary) as (client, user, quota):
        r = await client.post(PATH, json=CHAT | {"stream": True})
        assert r.status_code == 400 and not quota.commands
        r = await client.post(PATH, json=CHAT)
        assert r.status_code == 422 and r.json()["error"]["code"] == "output_blocked"
        assert canary not in r.text + caplog.text
        assert await balances(ledger, user) == (0, 1)
        assert (
            await client.post(
                RATE, json={"request_id": r.headers["x-request-id"], "rating": 1}
            )
        ).status_code == 404


@pytest.mark.parametrize("stream", [False, True])
async def test_tenant_feedback(ledger, stream):
    other, _ = await seed(ledger)
    async with session(ledger) as (client, user, quota):
        r = await client.post(PATH, json=CHAT | {"stream": stream})
        assert r.status_code == 200
        body = {"request_id": r.headers["x-request-id"], "rating": 1}
        before = await balances(ledger, user)
        commands = list(quota.commands)
        bad = await client.post(
            RATE, json=body, headers={"Authorization": "Bearer " + other}
        )
        missing = await client.post(RATE, json=body | {"request_id": uuid4().hex})
        assert (
            bad.status_code == missing.status_code == 404
            and bad.json() == missing.json()
        )
        assert (
            await client.post(RATE, json=body, headers={"Authorization": "invalid"})
        ).status_code == 401
        for patch in (
            {"rating": 0},
            {"rating": True},
            {"rating": "1"},
            {"rating": 2},
            {"comment": "private"},
            {"request_id": "bad"},
        ):
            assert (await client.post(RATE, json=body | patch)).status_code == 400
        assert (
            await client.post(RATE, json=body | {"comment": "x" * 1100})
        ).status_code == 413
        results = await asyncio.gather(
            *(client.post(RATE, json=body) for _ in range(4))
        )
        assert all(r.status_code == 204 and not r.content for r in results)
        assert (await client.post(RATE, json=body | {"rating": -1})).status_code == 409
        assert await balances(ledger, user) == before and commands == quota.commands
        async with ledger.db.connect() as conn:
            assert (
                await conn.execute(
                    text("SELECT rating FROM gateway_feedback WHERE tenant=:t"),
                    {"t": user.tenant.hex},
                )
            ).scalars().all() == [1]


async def test_disabled_does_not_register(ledger):
    async with session(ledger, "off", False) as (client, user, _):
        r = await client.post(PATH, json=CHAT)
        assert r.status_code == 200
        assert (
            await client.post(
                RATE, json={"request_id": r.headers["x-request-id"], "rating": 1}
            )
        ).status_code == 404
        async with ledger.db.connect() as conn:
            assert (
                await conn.scalar(
                    text("SELECT COUNT(*) FROM gateway_feedback WHERE tenant=:t"),
                    {"t": user.tenant.hex},
                )
                == 0
            )


async def test_feedback_eligibility_rolls_back_with_usage(ledger, monkeypatch):
    _, user = await seed(ledger)
    attempt = uuid4()
    request_id = uuid4().hex
    await ledger.reserve(user, attempt, request_id, 5)

    async def fail(*args):
        raise RuntimeError

    with monkeypatch.context() as patch:
        patch.setattr("ai_gateway.ledger.append", fail)
        with pytest.raises(RuntimeError):
            await ledger.settle(user.tenant, attempt, 2, feedback=True)
    assert await balances(ledger, user) == (5, 0)
    async with ledger.db.connect() as conn:
        assert (
            await conn.scalar(
                text("SELECT COUNT(*) FROM gateway_feedback WHERE attempt=:a"),
                {"a": attempt.hex},
            )
            == 0
        )
    await ledger.settle(user.tenant, attempt, 2, feedback=True)
    await ledger.settle(user.tenant, attempt, 2, feedback=True)
    await ledger.rate(user.tenant, request_id, -1)
    assert await balances(ledger, user) == (0, 2)


async def test_competing_feedback(ledger):
    async with session(ledger) as (client, user, _):
        completion = await client.post(PATH, json=CHAT)
        identifier = completion.headers["x-request-id"]
        replies = await asyncio.gather(
            *(
                client.post(RATE, json={"request_id": identifier, "rating": r})
                for r in (1, -1)
            )
        )
        assert sorted(r.status_code for r in replies) == [204, 409]
        assert await balances(ledger, user) == (0, 1)


async def test_env_defaults_and_local_mode(monkeypatch):
    monkeypatch.setenv("GATEWAY_KEY", "fixture")
    monkeypatch.delenv("GATEWAY_DATABASE_URL", raising=False)
    monkeypatch.delenv("GATEWAY_REDIS_URL", raising=False)
    monkeypatch.delenv("GATEWAY_SCREENING", raising=False)
    monkeypatch.delenv("GATEWAY_FEEDBACK", raising=False)
    assert Settings.load().screening == "off" and not Settings.load().feedback_enabled
    monkeypatch.setenv("GATEWAY_SCREENING", "full")
    monkeypatch.setenv("GATEWAY_FEEDBACK", "true")
    config = Settings.load()
    assert config.feedback_enabled and config.screening == "full"
    app = create_app(config)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client,
    ):
        assert (await client.post(RATE, json={})).status_code == 401
        assert (
            await client.post(
                RATE, json={}, headers={"Authorization": "Bearer fixture"}
            )
        ).status_code == 404
