"""Run on a fresh local librdkafka mock cluster, or a disposable empty Kafka broker."""

import asyncio
import os
import sys
import tempfile
from uuid import uuid4

from confluent_kafka import Producer
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from ai_gateway.events import DLQ, INFERENCE, relay
from ai_gateway.ledger import Ledger, migrate
from services.event_worker import consume_one, consumer_for, producer_for, publish
from tests.integration.test_events import charge


async def main(db_url):
    brokers = os.getenv("TEST_KAFKA_BROKERS")
    if not brokers:
        owner = Producer({"test.mock.num.brokers": 1, "log_level": 0})
        broker = next(iter(owner.list_topics(timeout=5).brokers.values()))
        brokers = f"{broker.host}:{broker.port}"
        print("Using librdkafka mock broker")
    db = create_async_engine(db_url)
    producer = producer_for(brokers)
    version = uuid4().hex

    async def send(topic, key, body):
        await asyncio.to_thread(publish, producer, topic, key, body)

    try:
        await migrate(db)
        _, key, body = await charge(Ledger(db))
        assert await relay(db, send) == 1
        await send(INFERENCE, key, body)
        await send(INFERENCE, key, b"synthetic-invalid")
        consumer = consumer_for(brokers, version)
        results = []
        try:
            async with asyncio.timeout(40):
                while len(results) < 3:
                    result = await consume_one(db, consumer, version)
                    if result:
                        results.append(result)
        finally:
            await asyncio.to_thread(consumer.close)
        assert results == ["applied", "duplicate", "quarantined"], results
        assert await relay(db, send) == 1
        async with db.connect() as conn:
            assert (
                await conn.scalar(text("SELECT sum(generated) FROM gateway_usage")) == 4
            )
            assert (
                await conn.scalar(
                    text(
                        "SELECT count(*) FROM gateway_outbox WHERE topic=:t AND published_at IS NOT NULL"
                    ),
                    {"t": DLQ},
                )
                == 1
            )
        print(results, "generated=4, DLQ acknowledged=1")
    finally:
        await db.dispose()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        url = f"sqlite+aiosqlite:///{d}/smoke.db"
        if "--scratch-postgres" in sys.argv:
            url = os.environ["TEST_LEDGER_URL"].rsplit("/", 1)[0] + "/kafka_smoke"
        asyncio.run(main(url))
