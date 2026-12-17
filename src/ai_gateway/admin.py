"""Offline operator commands. No secrets in argv or command output."""

import argparse
import asyncio
import os
import time
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from .ledger import Ledger, digest, migrate


async def run(args: argparse.Namespace) -> None:
    engine = create_async_engine(
        os.environ["GATEWAY_DATABASE_URL"], hide_parameters=True
    )
    try:
        if args.action == "migrate":
            await migrate(engine)
        elif args.action == "settle":
            await Ledger(engine).settle(args.tenant, args.attempt, args.used)
        elif args.action == "pending":
            async with engine.connect() as conn:
                rows = await conn.execute(
                    text("""SELECT tenant,attempt,request_id,reserved,created_at
                    FROM gateway_attempt WHERE used IS NULL ORDER BY created_at LIMIT 100""")
                )
                for row in rows:
                    print(*row)
        else:
            key = os.environ["TENANT_KEY"]
            if (
                len(key) < 32
                or not key.isascii()
                or not key.isprintable()
                or " " in key
                or key == os.getenv("UPSTREAM_KEY")
            ):
                raise ValueError(
                    "Use an independent random bearer key of at least 32 characters"
                )
            tenant = uuid4().hex
            now = int(time.time())
            async with engine.begin() as conn:
                await conn.execute(
                    text("""INSERT INTO gateway_policy
                 (tenant,key_hash,model,revision,enabled,rpm,tpm,slots)
                 VALUES (:tenant,:key,:model,1,1,:rpm,:tpm,:slots)"""),
                    {
                        "tenant": tenant,
                        "key": digest(key),
                        "model": args.model,
                        "rpm": args.rpm,
                        "tpm": args.tpm,
                        "slots": args.slots,
                    },
                )
                await conn.execute(
                    text("""INSERT INTO gateway_budget
                 (tenant,window_id,starts,ends,token_limit) VALUES (:tenant,:window,:starts,:ends,:cap)"""),
                    {
                        "tenant": tenant,
                        "window": uuid4().hex,
                        "starts": now,
                        "ends": now + args.seconds,
                        "cap": args.limit,
                    },
                )
            print(tenant)
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("migrate")
    commands.add_parser("pending")
    settle = commands.add_parser("settle")
    settle.add_argument("tenant", type=UUID)
    settle.add_argument("attempt", type=UUID)
    settle.add_argument("used", type=int)
    add = commands.add_parser("create")
    add.add_argument("--model", required=True)
    for name in ["limit", "seconds", "rpm", "tpm", "slots"]:
        add.add_argument("--" + name, type=int, required=True)
    args = parser.parse_args()
    try:
        asyncio.run(run(args))
    except Exception as exc:  # noqa: BLE001 - suppress secret-bearing database errors
        parser.exit(1, f"Operator command failed ({type(exc).__name__})\n")


if __name__ == "__main__":
    main()
