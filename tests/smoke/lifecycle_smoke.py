"""Roll isolated gateway processes sharing disposable SQLite and Redis."""

import asyncio
import os
import time
from contextlib import ExitStack
from tempfile import TemporaryDirectory

import httpx
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import create_async_engine

from ai_gateway.accounting import Accounting
from ai_gateway.config import Settings
from ai_gateway.ledger import Ledger, migrate
from ai_gateway.main import create_app as gateway
from tests.integration.test_ledger import CHAT, PATH, balances, seed
from tests.smoke.redis_smoke import isolated
from tests.smoke.tcp_smoke import server


def create_app():
    ledger = Ledger(create_async_engine(os.environ["SCRATCH_DB"]))
    redis = Redis.from_url(os.environ["SCRATCH_REDIS"], decode_responses=True)
    app = gateway(Settings.load(), accounting=Accounting(ledger, redis))
    return app


async def setup(url):
    engine = create_async_engine(url)
    try:
        await migrate(engine)
        return await seed(Ledger(engine), 12)
    finally:
        await engine.dispose()


async def check(url, user):
    engine = create_async_engine(url)
    try:
        return await balances(Ledger(engine), user)
    finally:
        await engine.dispose()


def main():
    with (
        TemporaryDirectory() as tmp,
        isolated() as (cli, port, password),
        ExitStack() as stack,
    ):
        url = f"sqlite+aiosqlite:///{tmp}/shared.db"
        key, user = asyncio.run(setup(url))
        mock_process = []
        mock = stack.enter_context(
            server(
                "services.mock_provider:app",
                MOCK_CHUNK_DELAY_MS="400",
                processes=mock_process,
            )
        )
        client = stack.enter_context(
            httpx.Client(trust_env=False, headers={"Authorization": "Bearer " + key})
        )

        def launch():
            processes = []
            base = stack.enter_context(
                server(
                    "tests.smoke.lifecycle_smoke:create_app",
                    processes=processes,
                    GATEWAY_KEY="fixture",
                    UPSTREAM_URL=mock + "/v1",
                    SCRATCH_DB=url,
                    SCRATCH_REDIS=f"redis://:{password}@127.0.0.1:{port}",
                )
            )
            assert client.get(base + "/readyz").json() == {"ready": True}
            return base, processes[0]

        first, old = launch()
        second, peer = launch()
        with client.stream(
            "POST", first + PATH, json=CHAT | {"stream": True}
        ) as stream:
            stream.raise_for_status()
            lines = stream.iter_lines()
            assert next(lines).startswith("data: ")
            start = time.monotonic()
            old.terminate()
            assert client.get(second + "/readyz").status_code == 200
            assert "data: [DONE]" in list(lines)
        old.wait(5)
        print(
            "SIGTERM stream completed, exit ms",
            round(1000 * (time.monotonic() - start)),
        )
        assert asyncio.run(check(url, user)) == (0, 2)
        third, _ = launch()
        assert client.post(second + PATH, json=CHAT).status_code == 200
        peer.kill()
        peer.wait(5)
        assert client.get(third + "/readyz").status_code == 200
        assert client.post(third + PATH, json=CHAT).status_code == 429
        assert asyncio.run(check(url, user)) == (0, 3)
        assert cli("ZCARD", "gateway:{" + user.tenant.hex + "}:leases") == "0"
        print(
            "Replacement enforced shared budget after SIGKILL, spent 3, held 0, leases 0"
        )
        victim, worker = launch()
        with client.stream(
            "POST", victim + PATH, json=CHAT | {"stream": True, "max_tokens": 8}
        ) as stream:
            stream.raise_for_status()
            lines = stream.iter_lines()
            assert next(lines).startswith("data: ")
            worker.kill()
            worker.wait(5)
            try:
                assert "data: [DONE]" not in list(lines)
            except (httpx.RemoteProtocolError, httpx.ReadError):
                pass
        assert asyncio.run(check(url, user)) == (8, 3)
        assert (
            client.post(third + PATH, json=CHAT | {"max_tokens": 2}).status_code == 429
        )
        print("Midstream SIGKILL retained 8 pending tokens, replacement denied 2")
        mock_process[0].kill()
        mock_process[0].wait(5)
        response = client.post(third + PATH, json=CHAT | {"max_tokens": 1})
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "provider_unavailable"
        assert asyncio.run(check(url, user)) == (8, 3)
        assert client.get(third + "/readyz").status_code == 200
        print(
            "Provider loss",
            response.status_code,
            response.json()["error"]["code"],
            "readiness",
            client.get(third + "/readyz").status_code,
        )


if __name__ == "__main__":
    main()
