"""Local Kafka relay and manual-offset projection consumer."""

import argparse
import asyncio
import os
import re
from collections.abc import Awaitable, Callable

from confluent_kafka import Consumer, KafkaError, Message, Producer
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from ai_gateway.events import INFERENCE, project, relay


class BrokerFailure(Exception):
    pass


def publish(producer: Producer, topic: str, key: bytes, body: bytes) -> None:
    delivered = False

    def ack(err: KafkaError | None, message: Message) -> None:
        nonlocal delivered
        delivered = err is None

    producer.produce(topic, key=key, value=body, on_delivery=ack)
    if producer.flush(12) or not delivered:
        raise BrokerFailure("delivery_unconfirmed")


def producer_for(brokers: str) -> Producer:
    return Producer(
        {
            "bootstrap.servers": brokers,
            "enable.idempotence": True,
            "acks": "all",
            "message.timeout.ms": 10000,
            "log_level": 0,
        }
    )


def consumer_for(brokers: str, version: str) -> Consumer:
    client = Consumer(
        {
            "bootstrap.servers": brokers,
            "group.id": "gateway-usage-" + version,
            "enable.auto.commit": False,
            "enable.auto.offset.store": False,
            "auto.offset.reset": "earliest",
            "log_level": 0,
        }
    )
    client.subscribe([INFERENCE])
    return client


async def consume_one(db: AsyncEngine, consumer: Consumer, version: str) -> str | None:
    msg = await asyncio.to_thread(consumer.poll, 1.0)
    if msg is None:
        return None
    if msg.error():
        raise BrokerFailure("poll_failed")
    partition, offset = msg.partition(), msg.offset()
    if partition is None or offset is None:
        raise BrokerFailure("missing_coordinates")
    result = await project(db, version, msg.key(), msg.value(), partition, offset)
    offsets = await asyncio.to_thread(consumer.commit, message=msg, asynchronous=False)
    if not offsets or any(item.error for item in offsets):
        raise BrokerFailure("commit_unconfirmed")
    return result


async def retry(operation: Callable[[], Awaitable[int]]) -> int:
    for delay in (0.25, 0.5, 1.0):
        try:
            return await operation()
        except (OperationalError, BrokerFailure):
            await asyncio.sleep(delay)
    return await operation()


async def run(mode: str, version: str) -> None:
    brokers = os.environ["KAFKA_BOOTSTRAP_SERVERS"]
    db = create_async_engine(os.environ["GATEWAY_DATABASE_URL"], hide_parameters=True)
    try:
        if mode == "relay":
            producer = producer_for(brokers)

            async def send(topic: str, key: bytes, body: bytes) -> None:
                await asyncio.to_thread(publish, producer, topic, key, body)

            while True:
                if not await retry(lambda: relay(db, send)):
                    await asyncio.sleep(0.5)
        else:
            # Exit on any uncommitted failure. Polling the next record could skip it.
            consumer = consumer_for(brokers, version)
            try:
                while True:
                    await consume_one(db, consumer, version)
            finally:
                await asyncio.to_thread(consumer.close)
    finally:
        await db.dispose()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("relay", "consume"))
    parser.add_argument("--projection", default="v1")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", args.projection):
        parser.error("invalid projection")
    try:
        asyncio.run(run(args.mode, args.projection))
    except Exception as exc:  # noqa: BLE001 - avoid leaking broker and database details
        parser.exit(1, f"Worker stopped ({type(exc).__name__})\n")


if __name__ == "__main__":
    main()
