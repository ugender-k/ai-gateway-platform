import asyncio
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID, uuid4

import httpx
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import create_async_engine

from .config import Settings
from .contracts import Failure, Usage
from .ledger import Ledger, Principal
from .quota import release

log = logging.getLogger("uvicorn.error")


@dataclass
class Hold:
    attempt: UUID
    amount: int
    ledger: Ledger | None = None
    user: Principal | None = None
    settled: bool = False
    observed_response: bool = False

    async def confirm(self, usage: Usage | None, *, feedback: bool = False) -> None:
        if not self.ledger or not self.user or usage is None:
            return
        if (
            usage.completion_tokens > self.amount
            or usage.total_tokens != usage.prompt_tokens + usage.completion_tokens
        ):
            raise Failure(502, "invalid_usage")
        await self.ledger.settle(
            self.user.tenant, self.attempt, usage.completion_tokens, feedback=feedback
        )
        self.settled = True


class Commands(Protocol):
    async def execute_command(self, *args: str) -> object: ...


@dataclass
class Accounting:
    ledger: Ledger
    redis: Commands

    async def remaining(self, user: Principal) -> int:
        try:
            return await self.ledger.remaining(user)
        except (OSError, SQLAlchemyError, TimeoutError):
            raise Failure(503, "accounting_unavailable") from None

    async def authenticate(self, key: str, model: str) -> Principal:
        try:
            return await self.ledger.identify(key, model)
        except (SQLAlchemyError, OSError, TimeoutError):
            raise Failure(503, "accounting_unavailable") from None


@asynccontextmanager
async def stores(settings: Settings) -> AsyncIterator[Accounting | None]:
    if settings.database is None or settings.redis_url is None:
        yield None
        return
    engine = create_async_engine(
        settings.database.get_secret_value(), hide_parameters=True
    )
    try:
        async with Redis.from_url(
            settings.redis_url.get_secret_value(),
            decode_responses=True,
            retry=Retry(NoBackoff(), 0),
            socket_timeout=2,
        ) as redis:
            yield Accounting(Ledger(engine), redis)
    finally:
        await engine.dispose()


@asynccontextmanager
async def authorize(
    account: Accounting | None,
    user: Principal | None,
    request_id: str,
    amount: int,
    deadline: float,
) -> AsyncIterator[Hold]:
    attempt = uuid4()
    if account is None:
        yield Hold(attempt, amount)
        return
    if user is None:
        raise Failure(403, "missing_tenant")
    ttl = max(1, int((deadline - asyncio.get_running_loop().time()) * 1000) + 1000)
    try:
        verdict = await account.redis.execute_command(
            *user.quota.command(user.tenant, attempt, amount, ttl)
        )
        if verdict != "allowed":
            if verdict in ("requests", "tokens", "concurrency"):
                raise Failure(429, "quota_exceeded")
            raise Failure(503, "quota_unavailable")
        try:
            try:
                await account.ledger.reserve(user, attempt, request_id, amount)
            except (OSError, TimeoutError):
                raise Failure(503, "accounting_unavailable") from None
            hold = Hold(attempt, amount, account.ledger, user)
            try:
                yield hold
            except (httpx.ConnectError, httpx.ConnectTimeout):
                if not hold.settled and not hold.observed_response:
                    await account.ledger.settle(user.tenant, attempt, 0)
                    hold.settled = True
                raise
            finally:
                if not hold.settled:
                    log.warning(
                        json.dumps(
                            {
                                "event": "usage_pending",
                                "request_id": request_id,
                                "attempt_id": attempt.hex,
                            }
                        )
                    )
        finally:
            try:
                async with asyncio.timeout(0.1):
                    await account.redis.execute_command(*release(user.tenant, attempt))
            except (RedisError, TimeoutError, OSError):
                log.warning("lease_release_pending")
    except (RedisError, SQLAlchemyError):
        raise Failure(503, "accounting_unavailable") from None
