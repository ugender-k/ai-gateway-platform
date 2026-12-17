"""Required accounting events. Only the ledger creates authoritative usage."""

import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, uuid5

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

INFERENCE = "gateway.inference.v1"
DLQ = "gateway.dlq.v1"
Identifier = Annotated[str, Field(pattern="^[0-9a-f]{32}$")]

V2 = (
    """CREATE TABLE IF NOT EXISTS gateway_outbox (
 event_id VARCHAR(32) PRIMARY KEY, topic VARCHAR(64) NOT NULL,
 partition_key VARCHAR(32) NOT NULL, payload TEXT NOT NULL,
 created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
 published_at TIMESTAMP)""",
    """CREATE INDEX IF NOT EXISTS gateway_pending ON gateway_outbox(created_at,event_id)
 WHERE published_at IS NULL""",
    """CREATE TABLE IF NOT EXISTS gateway_usage (
 projection VARCHAR(64) NOT NULL, event_id VARCHAR(32) NOT NULL,
 tenant VARCHAR(32) NOT NULL, window_id VARCHAR(32) NOT NULL,
 attempt VARCHAR(32) NOT NULL, generated INTEGER NOT NULL CHECK(generated>=0),
 PRIMARY KEY(projection,event_id), UNIQUE(projection,attempt))""",
)


class UsageEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: Literal[1]
    event_type: Literal["tokens.consumed"]
    event_id: Identifier
    occurred_at: AwareDatetime
    request_id: Identifier
    trace_id: Identifier
    tenant_id: Identifier
    attempt_id: Identifier
    window_id: str = Field(min_length=1, max_length=32)
    policy_version: int = Field(gt=0)
    unit: Literal["generated_tokens"]
    used: int = Field(ge=0, le=4096)


async def append(conn: AsyncConnection, event: UsageEvent) -> None:
    await conn.execute(
        text("""INSERT INTO gateway_outbox(event_id,topic,partition_key,payload)
                  VALUES (:id,:topic,:key,:body)"""),
        {
            "id": event.event_id,
            "topic": INFERENCE,
            "key": event.request_id,
            "body": event.model_dump_json(),
        },
    )


Send = Callable[[str, bytes, bytes], Awaitable[None]]


async def relay(db: AsyncEngine, send: Send, limit: int = 100) -> int:
    """Single publisher. Never hold a transaction while waiting for a broker ACK."""
    async with db.connect() as conn:
        rows = (
            await conn.execute(
                text("""SELECT event_id,topic,partition_key,payload
             FROM gateway_outbox WHERE published_at IS NULL ORDER BY created_at,event_id LIMIT :limit"""),
                {"limit": limit},
            )
        ).all()
    for row in rows:
        await send(row.topic, row.partition_key.encode(), row.payload.encode())
        async with db.begin() as conn:
            await conn.execute(
                text("""UPDATE gateway_outbox SET published_at=CURRENT_TIMESTAMP
                WHERE event_id=:id AND published_at IS NULL"""),
                {"id": row.event_id},
            )
    return len(rows)


async def project(
    db: AsyncEngine,
    version: str,
    key: bytes | None,
    body: bytes | None,
    partition: int,
    offset: int,
) -> str:
    """Return only after the projection or durable DLQ record commits."""
    event = None
    if body and len(body) <= 8192:
        try:
            event = UsageEvent.model_validate_json(body)
        except ValidationError:
            pass
    async with db.begin() as conn:
        if event and key == event.request_id.encode():
            # Compare to the retained canonical event before trusting amounts or IDs.
            canonical = await conn.scalar(
                text(
                    "SELECT payload FROM gateway_outbox WHERE topic=:topic AND event_id=:id"
                ),
                {"id": event.event_id, "topic": INFERENCE},
            )
            if canonical == event.model_dump_json():
                applied = await conn.scalar(
                    text("""INSERT INTO gateway_usage
                    (projection,event_id,tenant,window_id,attempt,generated)
                    VALUES (:version,:id,:tenant,:window,:attempt,:used)
                    ON CONFLICT(projection,event_id) DO NOTHING RETURNING event_id"""),
                    {
                        "version": version,
                        "id": event.event_id,
                        "tenant": event.tenant_id,
                        "window": event.window_id,
                        "attempt": event.attempt_id,
                        "used": event.used,
                    },
                )
                return "applied" if applied else "duplicate"
        # No raw message, headers, consumer-provided IDs or validation text.
        identity = uuid5(NAMESPACE_URL, f"{INFERENCE}/{partition}/{offset}").hex

        metadata = json.dumps(
            {
                "event_id": identity,
                "schema_version": 1,
                "event_type": "record.rejected",
                "occurred_at": datetime.now(UTC).isoformat(),
                "topic": INFERENCE,
                "partition": partition,
                "offset": offset,
                "reason": "invalid_accounting_event",
            }
        )
        await conn.execute(
            text("""INSERT INTO gateway_outbox(event_id,topic,partition_key,payload)
             VALUES (:id,:topic,:id,:body) ON CONFLICT(event_id) DO NOTHING"""),
            {"id": identity, "topic": DLQ, "body": metadata},
        )
        return "quarantined"
