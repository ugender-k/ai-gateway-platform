import asyncio
import time
from uuid import uuid4

import httpx
import pytest
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine

from ai_gateway.accounting import Accounting
from ai_gateway.config import Settings
from ai_gateway.contracts import Failure
from ai_gateway.ledger import Ledger, digest
from ai_gateway.main import create_app
from services.mock_provider import app as mock

pytestmark = pytest.mark.anyio
PATH = "/v1/chat/completions"
CHAT = {
    "messages": [{"role": "user", "content": "ping"}],
    "model": "gateway-default",
    "max_tokens": 10,
}


async def seed(ledger, limit=10, model="mock-text"):
    key = uuid4().hex
    tenant = uuid4()
    now = int(time.time())
    async with ledger.db.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO gateway_policy (tenant,key_hash,model,revision,enabled,rpm,tpm,slots) VALUES (:id,:key,:model,1,1,100,10000,3)"
            ),
            {"id": tenant.hex, "key": digest(key), "model": model},
        )
        await conn.execute(
            text(
                "INSERT INTO gateway_budget (tenant,window_id,starts,ends,token_limit) VALUES (:id,'test',:start,:end,:cap)"
            ),
            {"id": tenant.hex, "start": now - 300, "end": now + 3600, "cap": limit},
        )
    return key, await ledger.identify(key, model)


async def balances(ledger, user):
    async with ledger.db.connect() as conn:
        return tuple(
            (
                await conn.execute(
                    text("SELECT held,spent FROM gateway_budget WHERE tenant=:t"),
                    {"t": user.tenant.hex},
                )
            ).one()
        )


async def test_replica_race(ledger):
    _, user = await seed(ledger, 100)
    second = create_async_engine(ledger.db.url)

    async def compete(i):
        attempt = uuid4()
        try:
            await (Ledger(second) if i % 2 else ledger).reserve(
                user, attempt, uuid4().hex, 10
            )
            return attempt
        except Failure as exc:
            assert exc.code == "reservation_denied"

    try:
        won = [a for a in await asyncio.gather(*(compete(i) for i in range(25))) if a]
        assert len(won) == 10 and await balances(ledger, user) == (100, 0)
        await asyncio.gather(
            *(Ledger(second).settle(user.tenant, won[0], 3) for _ in range(8))
        )
        assert await balances(ledger, user) == (90, 3)
    finally:
        await second.dispose()


async def test_crash_replay(ledger):
    _, user = await seed(ledger, 1000)
    _, other = await seed(ledger)
    attempt = uuid4()
    await ledger.reserve(user, attempt, uuid4().hex, 1000)
    await ledger.db.dispose()
    assert await balances(ledger, user) == (1000, 0)
    with pytest.raises(Failure):
        await ledger.settle(other.tenant, attempt, 1)
    with pytest.raises(Failure):
        await ledger.settle(user.tenant, attempt, 1001)
    await ledger.settle(user.tenant, attempt, 350)
    await ledger.settle(user.tenant, attempt, 350)
    with pytest.raises(Failure):
        await ledger.settle(user.tenant, attempt, 0)
    with pytest.raises(IntegrityError):
        await ledger.reserve(user, attempt, uuid4().hex, 1)
    assert await balances(ledger, user) == (0, 350)
    assert await balances(ledger, other) == (0, 0)


class RedisFixture:
    def __init__(self, mode):
        self.mode = mode
        self.commands = []

    async def execute_command(self, *args):
        self.commands.append(args[0])
        if self.mode == "outage":
            raise RedisError
        return "concurrency" if self.mode == "quota" else "allowed"


@pytest.mark.parametrize(
    "mode,status,balance",
    [
        ("ok", 200, (0, 1)),
        ("stream", 200, (0, 2)),
        ("over", 429, (0, 0)),
        ("quota", 429, (0, 0)),
        ("outage", 503, (0, 0)),
        ("unknown", 200, (10, 0)),
        ("ambiguous", 504, (10, 0)),
        ("connect", 503, (0, 0)),
        ("wrong", 403, (0, 0)),
        ("badkey", 401, (0, 0)),
        ("invalid", 502, (10, 0)),
    ],
)
async def test_shared(ledger, mode, status, balance):
    key, user = await seed(
        ledger, 9 if mode == "over" else 10, "other" if mode == "wrong" else "mock-text"
    )
    redis = RedisFixture(mode)
    calls = []

    async def serve(request):
        calls.append(1)
        if mode == "ambiguous":
            raise httpx.ReadTimeout("unknown")
        if mode == "connect":
            raise httpx.ConnectError("down")
        response = await httpx.ASGITransport(app=mock).handle_async_request(request)
        if mode in {"unknown", "invalid"}:
            await response.aread()
            obj = response.json()
            if mode == "unknown":
                del obj["usage"]
            else:
                obj["usage"]["completion_tokens"] = 11
            return httpx.Response(200, json=obj)
        return response

    app = create_app(
        Settings(key="fallback"), httpx.MockTransport(serve), Accounting(ledger, redis)
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client,
    ):
        r = await client.post(
            PATH,
            json=CHAT | {"stream": mode == "stream"},
            headers={
                "Authorization": "Bearer " + ("fallback" if mode == "badkey" else key)
            },
        )
        assert r.status_code == status
        assert await balances(ledger, user) == balance
        if mode in {"over", "badkey", "wrong", "outage", "quota"}:
            assert not calls
        if mode == "over":
            assert redis.commands == ["EVAL", "ZREM"]


async def test_no_window_or_stale_policy(ledger):
    _, user = await seed(ledger, 100)
    for query in [
        "UPDATE gateway_policy SET revision=2 WHERE tenant=:t",
        "UPDATE gateway_budget SET starts=1,ends=2 WHERE tenant=:t",
    ]:
        async with ledger.db.begin() as conn:
            await conn.execute(text(query), {"t": user.tenant.hex})
        with pytest.raises(Failure):
            await ledger.reserve(user, uuid4(), uuid4().hex, 5)
        async with ledger.db.begin() as conn:
            await conn.execute(
                text("UPDATE gateway_policy SET revision=1 WHERE tenant=:t"),
                {"t": user.tenant.hex},
            )
    assert await balances(ledger, user) == (0, 0)


async def test_release_after_final_body(ledger):
    key, user = await seed(ledger)

    class Delayed(RedisFixture):
        async def execute_command(self, *args):
            if args[0] == "ZREM":
                await asyncio.sleep(0.01)
            return await super().execute_command(*args)

    redis = Delayed("ok")
    app = create_app(
        Settings(key="fixture"),
        httpx.ASGITransport(app=mock),
        Accounting(ledger, redis),
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client,
    ):
        r = await client.post(
            PATH, json=CHAT, headers={"Authorization": "Bearer " + key}
        )
        assert r.status_code == 200 and redis.commands == ["EVAL", "ZREM"]
        assert await balances(ledger, user) == (0, 1)


async def test_shared_config():
    db = "postgresql+asyncpg://localhost/fixture"
    redis = "redis://localhost"
    assert Settings(database=db, redis_url=redis).key is None
    for shape in [
        {"database": db},
        {"redis_url": redis},
        {"database": db, "redis_url": redis, "key": "fallback"},
    ]:
        with pytest.raises(ValueError):
            Settings(**shape)
