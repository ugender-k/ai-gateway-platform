import asyncio
import json
from uuid import uuid4

import pytest
from sqlalchemy import text

from ai_gateway.events import DLQ, INFERENCE, project, relay
from services.event_worker import consume_one
from tests.integration.test_ledger import balances, seed

pytestmark = pytest.mark.anyio


async def charge(store):
    _, user = await seed(store)
    attempt = uuid4()
    request = uuid4().hex
    await store.reserve(user, attempt, request, 10)
    await store.settle(user.tenant, attempt, 4)
    await store.settle(user.tenant, attempt, 4)
    async with store.db.connect() as conn:
        row = (
            await conn.execute(
                text(
                    "SELECT event_id,payload FROM gateway_outbox WHERE partition_key=:key"
                ),
                {"key": request},
            )
        ).one()
    return user, request.encode(), row.payload.encode()


async def test_append_failure_rolls_back(ledger, monkeypatch):
    _, user = await seed(ledger)
    attempt = uuid4()
    await ledger.reserve(user, attempt, uuid4().hex, 10)

    async def fail(*args):
        raise RuntimeError

    monkeypatch.setattr("ai_gateway.ledger.append", fail)
    with pytest.raises(RuntimeError):
        await ledger.settle(user.tenant, attempt, 4)
    assert await balances(ledger, user) == (10, 0)


async def test_relay_replay(ledger):
    user, key, body = await charge(ledger)
    messages = []

    async def send(topic, k, b):
        if k == key:
            messages.append((topic, k, b))
            if len(messages) == 1:
                raise RuntimeError("lost ack")

    with pytest.raises(RuntimeError):
        await relay(ledger.db, send, 10000)
    await relay(ledger.db, send, 10000)
    await relay(ledger.db, send, 10000)
    assert messages == [(INFERENCE, key, body)] * 2
    version = uuid4().hex
    results = await asyncio.gather(
        *(project(ledger.db, version, key, body, 0, i) for i in range(5))
    )
    assert results.count("applied") == 1 and results.count("duplicate") == 4
    assert await project(ledger.db, uuid4().hex, key, body, 0, 0) == "applied"
    assert await balances(ledger, user) == (0, 4)


async def test_crash_before_commit(ledger):
    _, k, b = await charge(ledger)
    version = uuid4().hex

    class Record:
        def key(self):
            return k

        def value(self):
            return b

        def partition(self):
            return 0

        def offset(self):
            return 1

        def error(self):
            return None

    class Group:
        commits = 0

        def poll(self, timeout):
            return Record()

        def commit(self, **kwargs):
            self.commits += 1
            assert not kwargs["asynchronous"]
            if self.commits == 1:
                raise RuntimeError("offset rejected")
            return [type("Offset", (), {"error": None})()]

    consumer = Group()
    with pytest.raises(RuntimeError):
        await consume_one(ledger.db, consumer, version)
    await ledger.db.dispose()
    assert await consume_one(ledger.db, consumer, version) == "duplicate"
    async with ledger.db.connect() as conn:
        assert (
            await conn.scalar(
                text("SELECT sum(generated) FROM gateway_usage WHERE projection=:v"),
                {"v": version},
            )
            == 4
        )


async def test_poison(ledger):
    _, key, body = await charge(ledger)
    offset = uuid4().int % (2**48)
    version = uuid4().hex
    for i, b in enumerate(
        [
            b"canary-secret",
            None,
            body + b"x" * 8192,
            json.dumps(dict(json.loads(body), used=2)).encode(),
        ]
    ):
        for _ in range(2):
            assert (
                await project(ledger.db, version, key, b, 1, offset + i)
                == "quarantined"
            )
    async with ledger.db.connect() as conn:
        rows = await conn.scalars(
            text("SELECT payload FROM gateway_outbox WHERE topic=:topic"),
            {"topic": DLQ},
        )
        relevant = [s for s in rows if offset <= json.loads(s)["offset"] < offset + 4]
        assert len(relevant) == 4 and "canary" not in str(relevant)
        assert (
            await conn.scalar(
                text("SELECT count(*) FROM gateway_usage WHERE projection=:v"),
                {"v": version},
            )
            == 0
        )


async def test_abrupt_process_exit_after_sql(tmp_path):
    """The consumer process exits without running cleanup or committing the offset."""
    import os
    import sys
    from pathlib import Path

    from sqlalchemy.ext.asyncio import create_async_engine

    from ai_gateway.ledger import Ledger, migrate

    url = f"sqlite+aiosqlite:///{tmp_path}/restart.db"
    db = create_async_engine(url)
    try:
        await migrate(db)
        _, key, body = await charge(Ledger(db))
        await db.dispose()
        script = """
import asyncio,os,sys
from sqlalchemy.ext.asyncio import create_async_engine
from ai_gateway.events import project
async def run():
    db=create_async_engine(sys.argv[1])
    result=await project(db,'restart',sys.argv[2].encode(),sys.stdin.buffer.read(),0,7)
    os._exit(23 if result=='applied' else 24)
asyncio.run(run())
"""
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-c",
            script,
            url,
            key.decode(),
            stdin=asyncio.subprocess.PIPE,
            env={
                "PATH": os.environ["PATH"],
                "PYTHONPATH": str(Path(__file__).resolve().parents[2] / "src"),
            },
        )
        await proc.communicate(body)
        assert proc.returncode == 23
        assert await project(db, "restart", key, body, 0, 7) == "duplicate"
        async with db.connect() as conn:
            assert (
                await conn.scalar(text("SELECT sum(generated) FROM gateway_usage")) == 4
            )
    finally:
        await db.dispose()
