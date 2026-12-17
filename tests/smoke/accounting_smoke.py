"""Two gateway replicas, isolated Redis and a scratch SQL database."""

import asyncio
import os
from contextlib import AsyncExitStack
from tempfile import TemporaryDirectory

import httpx
from redis.asyncio import Redis
from redis_smoke import isolated
from sqlalchemy.ext.asyncio import create_async_engine

from ai_gateway.accounting import Accounting
from ai_gateway.config import Settings
from ai_gateway.ledger import Ledger, migrate
from ai_gateway.main import create_app
from services.mock_provider import app as mock
from tests.integration.test_ledger import CHAT, PATH, balances, seed


async def check(url, port, password):
    calls = []

    async def provider(request):
        calls.append(1)
        return await httpx.ASGITransport(app=mock).handle_async_request(request)

    async with AsyncExitStack() as stack:
        clients = []
        for _ in range(2):
            engine = create_async_engine(url)
            stack.push_async_callback(engine.dispose)
            await migrate(engine)
            ledger = Ledger(engine)
            redis = await stack.enter_async_context(
                Redis(
                    host="127.0.0.1",
                    port=port,
                    password=password,
                    decode_responses=True,
                )
            )
            app = create_app(
                Settings(key="fixture"),
                httpx.MockTransport(provider),
                Accounting(ledger, redis),
            )
            await stack.enter_async_context(app.router.lifespan_context(app))
            clients.append(
                await stack.enter_async_context(
                    httpx.AsyncClient(
                        transport=httpx.ASGITransport(app=app),
                        base_url="http://gateway",
                    )
                )
            )
        key, user = await seed(ledger, 10)

        async def post(i):
            return await clients[i % 2].post(
                PATH, json=CHAT, headers={"Authorization": "Bearer " + key}
            )

        replies = await asyncio.gather(*(post(i) for i in range(20)))
        assert sum(r.status_code == 200 for r in replies) == 1 and len(calls) == 1
        assert sum(r.status_code == 429 for r in replies) == 19
        assert await balances(ledger, user) == (0, 1)
        assert await redis.zcard("gateway:{" + user.tenant.hex + "}:leases") == 0
        print(
            "Two replicas, 20 requests, one dispatch, one generated token spent, zero holds or leases"
        )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp, isolated() as (_, port, password):
        asyncio.run(
            check(
                os.getenv("TEST_LEDGER_URL", f"sqlite+aiosqlite:///{tmp}/test.db"),
                port,
                password,
            )
        )
