# State ownership

| Store | Ownership and constraints |
|---|---|
| PostgreSQL | Tenant, key verifier, versioned deployment and policy, budget window, reservation, attempt, ledger entry, outbox and consumed event |
| Redis | Expiring token buckets, leased concurrency slots and optional scoped cache |
| Analytics | Initially PostgreSQL projections, revisit ClickHouse on measured query or ingestion pressure |

Use fixed-point units and explicit currency or resource units. Serialize reservations against the tenant budget window with a conditional update and unique reservation key. Keep committed spend plus outstanding holds within the limit. Commit the hold before dispatch. Never hold a database transaction across inference.

Settle each attempt idempotently. Release unused funds only on confirmed usage or confirmed non-execution. Quarantine uncertain charges for reconciliation. A request ID alone cannot prove provider idempotency. Compensate transient quota leases on reservation denial. Do not assume cross-store atomicity.

For token buckets, refill to min(capacity, previous balance + elapsed × rate) and debit only when all required buckets permit it. Use atomic server-side updates and a common clock. Validate key placement before introducing Redis Cluster.

## Redis admission protocol

The quota module constructs a Redis EVAL command from a trusted tenant UUID, a fresh attempt UUID and server-owned integer limits. Both keys share a tenant hash tag. The hash stores request and token balances in 60,000 ticks per unit. Redis TIME supplies milliseconds. One minute of refill restores at most the configured capacity. A sorted set stores attempt IDs with lease expiry scores. The script removes expired leases and checks all limits before debiting either bucket. Short leases cannot truncate the lifetime of longer leases.

Use a lease covering the remaining absolute deadline and cleanup margin. ZREM by attempt ID releases concurrency idempotently. Never replay an uncertain admission with a new ID. Live duplicate detection lasts only through the lease. Durable attempt identity and reconciliation belong in PostgreSQL. Rate limits assume stable policy and non-evicting storage. Shared mode resolves tenant identity before using the protocol. See [accounting](../design/accounting.md). No client-provided tenant header or token estimate is trusted.

Run PYTHONPATH=src:. uv run --locked python tests/smoke/redis_smoke.py with redis-server and redis-cli installed. The test starts an authenticated ephemeral Redis instance with persistence disabled and uses synthetic tenants. redis-cli is only a test harness.
