"""Generated-token accounting. Each method owns one short database transaction."""

import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from .contracts import Failure
from .events import V2, UsageEvent, append
from .quota import Quota

# Additive migration. New versions must leave existing balances intact.
V1 = (
    """CREATE TABLE IF NOT EXISTS gateway_policy (
 tenant VARCHAR(32) PRIMARY KEY, key_hash VARCHAR(64) UNIQUE NOT NULL,
 model VARCHAR(256) NOT NULL, revision INTEGER NOT NULL CHECK(revision>0),
 enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
 rpm INTEGER NOT NULL CHECK(rpm BETWEEN 1 AND 1000000000),
 tpm INTEGER NOT NULL CHECK(tpm BETWEEN 1 AND 1000000000),
 slots INTEGER NOT NULL CHECK(slots BETWEEN 1 AND 1000000000))""",
    """CREATE TABLE IF NOT EXISTS gateway_budget (
 tenant VARCHAR(32) REFERENCES gateway_policy(tenant),
 window_id VARCHAR(32) NOT NULL, starts BIGINT NOT NULL, ends BIGINT NOT NULL,
 token_limit BIGINT NOT NULL CHECK(token_limit>=0),
 held BIGINT NOT NULL DEFAULT 0 CHECK(held>=0),
 spent BIGINT NOT NULL DEFAULT 0 CHECK(spent>=0),
 PRIMARY KEY(tenant,window_id), CHECK(ends>starts), CHECK(held+spent<=token_limit))""",
    """CREATE TABLE IF NOT EXISTS gateway_attempt (
 attempt VARCHAR(32) PRIMARY KEY, request_id VARCHAR(32) NOT NULL,
 tenant VARCHAR(32) NOT NULL, window_id VARCHAR(32) NOT NULL,
 revision INTEGER NOT NULL, reserved INTEGER NOT NULL CHECK(reserved BETWEEN 1 AND 4096),
 created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
 used INTEGER CHECK(used BETWEEN 0 AND reserved), settled_at TIMESTAMP,
 FOREIGN KEY(tenant,window_id) REFERENCES gateway_budget(tenant,window_id))""",
    """CREATE INDEX IF NOT EXISTS gateway_unsettled ON gateway_attempt(tenant,created_at) WHERE used IS NULL""",
)


V3 = (
    """CREATE TABLE IF NOT EXISTS gateway_feedback (
 tenant VARCHAR(32) NOT NULL REFERENCES gateway_policy(tenant),
 request_id VARCHAR(32) NOT NULL,
 attempt VARCHAR(32) NOT NULL UNIQUE REFERENCES gateway_attempt(attempt),
 rating INTEGER CHECK(rating IN (-1, 1)),
 rated_at TIMESTAMP,
 PRIMARY KEY(tenant,request_id))""",
)


async def migrate(db: AsyncEngine) -> None:
    async with db.begin() as conn:
        for statement in V1 + V2 + V3:
            await conn.execute(text(statement))


@dataclass(frozen=True)
class Principal:
    tenant: UUID
    revision: int
    model: str
    quota: Quota
    verifier: str = field(repr=False)


def digest(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


class Ledger:
    def __init__(self, db: AsyncEngine):
        self.db = db

    async def identify(self, key: str, model: str) -> Principal:
        verifier = digest(key)
        async with self.db.connect() as conn:
            row = (
                await conn.execute(
                    text("""SELECT tenant,revision,model,rpm,tpm,slots
              FROM gateway_policy WHERE key_hash=:key AND enabled=1"""),
                    {"key": verifier},
                )
            ).one_or_none()
        if row is None:
            raise Failure(401, "invalid_api_key")
        if row.model != model:
            raise Failure(403, "model_forbidden")
        return Principal(
            UUID(hex=row.tenant),
            row.revision,
            model,
            Quota(row.rpm, row.tpm, row.slots),
            verifier,
        )

    def clock_sql(self) -> str:
        return (
            "CAST(strftime('%s','now') AS INTEGER)"
            if self.db.dialect.name == "sqlite"
            else "EXTRACT(EPOCH FROM statement_timestamp())"
        )

    async def remaining(self, user: Principal) -> int:
        now = self.clock_sql()
        async with self.db.connect() as conn:
            rows = (
                await conn.execute(
                    text(f"""SELECT token_limit-held-spent FROM gateway_budget
                WHERE tenant=:tenant AND starts<={now} AND ends>{now}"""),
                    {"tenant": user.tenant.hex},
                )
            ).all()
            return int(rows[0][0]) if len(rows) == 1 else 0

    async def reserve(
        self, user: Principal, attempt: UUID, request_id: str, amount: int
    ) -> None:
        now = self.clock_sql()
        args = {
            "tenant": user.tenant.hex,
            "revision": user.revision,
            "key": user.verifier,
            "model": user.model,
            "amount": amount,
            "attempt": attempt.hex,
            "request_id": request_id,
        }
        async with self.db.begin() as conn:
            # The row update serializes competing replicas. Reject ambiguous windows.
            rows = (
                await conn.execute(
                    text(f"""UPDATE gateway_budget SET held=held+:amount
                WHERE tenant=:tenant AND starts<={now} AND ends>{now}
                AND EXISTS (SELECT 1 FROM gateway_policy WHERE tenant=:tenant AND enabled=1
                AND revision=:revision AND key_hash=:key AND model=:model)
                AND (SELECT COUNT(*) FROM gateway_budget WHERE tenant=:tenant AND starts<={now} AND ends>{now})=1
                AND token_limit-spent-held>=:amount RETURNING window_id"""),
                    args,
                )
            ).all()
            if len(rows) != 1:
                raise Failure(429, "reservation_denied")
            await conn.execute(
                text("""INSERT INTO gateway_attempt
                (attempt, request_id, tenant, window_id, revision, reserved)
                VALUES (:attempt,:request_id,:tenant,:window_id,:revision,:amount)"""),
                {**args, "window_id": rows[0].window_id},
            )

    async def rate(self, tenant: UUID, request_id: str, rating: int) -> None:
        if type(rating) is not int or rating not in (-1, 1):
            raise Failure(400, "invalid_feedback")
        args = {"tenant": tenant.hex, "request_id": request_id, "rating": rating}
        async with self.db.begin() as conn:
            updated = await conn.execute(
                text("""UPDATE gateway_feedback
                SET rating=:rating,rated_at=CURRENT_TIMESTAMP
                WHERE tenant=:tenant AND request_id=:request_id AND rating IS NULL
                RETURNING rating"""),
                args,
            )
            if updated.scalar_one_or_none() is not None:
                return
            previous = await conn.scalar(
                text("""SELECT rating FROM gateway_feedback
                WHERE tenant=:tenant AND request_id=:request_id"""),
                args,
            )
            if previous is None:
                raise Failure(404, "feedback_target_not_found")
            if previous != rating:
                raise Failure(409, "feedback_conflict")

    async def settle(
        self, tenant: UUID, attempt: UUID, used: int, *, feedback: bool = False
    ) -> None:
        if type(used) is not int or used < 0:
            raise Failure(502, "invalid_usage")
        args = {"tenant": tenant.hex, "attempt": attempt.hex, "used": used}
        async with self.db.begin() as conn:
            row = (
                await conn.execute(
                    text("""UPDATE gateway_attempt SET used=:used,settled_at=CURRENT_TIMESTAMP
                WHERE tenant=:tenant AND attempt=:attempt AND used IS NULL AND reserved>=:used
                RETURNING window_id,reserved,request_id,revision"""),
                    args,
                )
            ).one_or_none()
            if row is None:
                old = (
                    await conn.execute(
                        text(
                            "SELECT used FROM gateway_attempt WHERE tenant=:tenant AND attempt=:attempt"
                        ),
                        args,
                    )
                ).one_or_none()
                if old is None or old.used != used:
                    raise Failure(409, "settlement_conflict")
                return
            result = await conn.execute(
                text("""UPDATE gateway_budget SET held=held-:reserved, spent=spent+:used
                WHERE tenant=:tenant AND window_id=:window AND held>=:reserved RETURNING held"""),
                {**args, "window": row.window_id, "reserved": row.reserved},
            )
            result.one()
            if feedback and used > 0:
                await conn.execute(
                    text("""INSERT INTO gateway_feedback
                    (tenant, request_id, attempt) VALUES (:tenant,:request_id,:attempt)"""),
                    {**args, "request_id": row.request_id},
                )
            await append(
                conn,
                UsageEvent(
                    schema_version=1,
                    event_type="tokens.consumed",
                    event_id=uuid4().hex,
                    occurred_at=datetime.now(UTC),
                    request_id=row.request_id,
                    trace_id=row.request_id,
                    tenant_id=tenant.hex,
                    attempt_id=attempt.hex,
                    window_id=row.window_id,
                    policy_version=row.revision,
                    unit="generated_tokens",
                    used=used,
                ),
            )
