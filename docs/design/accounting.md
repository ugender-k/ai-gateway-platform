# Generated-token budgets

## Check the implementation

The default Compose deployment still runs in single-key mode. To test shared accounting from the repository root, install the locked environment and use the following checks. The Redis commands need redis-server and redis-cli locally.

```sh
uv sync --locked --python 3.12
uv run --locked pytest -q
PYTHONPATH=src:. uv run --locked python tests/smoke/accounting_smoke.py
bash tests/smoke/postgres_smoke.sh
```

The first two tests use temporary SQLite files unless TEST_LEDGER_URL is explicitly set. Only supply a disposable test database. The last command requires Docker and uses an ephemeral postgres:18 container, a random password and a loopback port. It runs the SQL tests and Redis integration, then stops its own container. It never selects an existing application database. The two replicas are independent ASGI apps with separate connection pools inside one process.

## Operator workflow

Use a dedicated PostgreSQL database. Set GATEWAY_DATABASE_URL to a postgresql+asyncpg:// URL through your secret manager. Set GATEWAY_REDIS_URL to a dedicated redis:// or rediss:// endpoint with no eviction. Use a migration role for the additive V1, V2 and V3 schemas and a restricted runtime role for the application. Keep credentials out of shell history. Unset GATEWAY_KEY in shared mode. Supplying a local key alongside either store is a startup error.

```sh
unset GATEWAY_KEY
export PYTHONPATH=src:.
uv run --locked python -m ai_gateway.admin migrate
export TENANT_KEY="$(openssl rand -hex 32)"
uv run --locked python -m ai_gateway.admin create --model mock-text \
  --limit 100000 --seconds 86400 --rpm 60 --tpm 8192 --slots 4
```

Store the generated tenant key securely before unsetting it. The database stores a SHA-256 verifier of high-entropy bearer material. Use a separate credential for upstream inference. Each tenant has one key, one deployment model and one explicitly provisioned time window in this increment. Windows do not renew automatically. Never supply tenant identity via a request header. The bearer key selects the tenant. The alias resolves to the configured model.

Start the mock and gateway using the native commands in [deployment](../guides/deployment.md), omitting the local key export. The stock Compose file does not pass the shared URLs. The gateway checks credentials on protected routes. Readiness only checks the local adapter and drain state. Store failures can still block traffic.

## Accounting rules

1. Authenticate against enabled policy and check the model. Apply local admission controls.
2. For each attempted dispatch, debit one request and max_tokens from Redis and acquire a lease. On SQL denial, release concurrency. Rate debits remain consumed. Lease expiry provides fallback cleanup.
3. Atomically increment held tokens if exactly one window is active and enough capacity remains. Insert a unique attempt in the same transaction. Recheck policy revision and key. Commit before contacting the provider.
4. For a verified completion, subtract the entire hold and add only completion_tokens to spent in one transaction. A 1,000-token hold and 350 used leave 650 available again. A confirmed connection failure settles zero before another attempt. Each retry has a new attempt ID.
5. For streaming, only a validated finish chunk with usage followed by [DONE] supplies a count. Providers omitting final usage leave the entire hold outstanding. Standalone usage-only events are outside this SSE subset. Never count text fragments as tokens.
6. Missing or inconsistent usage, possible execution after timeout and crashes can leave holds. No automatic refund occurs on age or lease expiry. The budget relies on the deployment honoring max_tokens. Over-limit usage is an incident and requires review.

## Reconciliation

Run these operator commands in a trusted terminal. The first lists up to 100 oldest outstanding rows. Match the tenant and attempt to independent provider evidence before settling. Do not settle a running request. If evidence is unavailable, leave it pending.

```sh
uv run --locked python -m ai_gateway.admin pending
uv run --locked python -m ai_gateway.admin settle "$TENANT_ID" "$ATTEMPT_ID" "$CONFIRMED_GENERATED_TOKENS"
```

Replaying an identical settlement is safe. A different count, wrong tenant or over-limit count is rejected. The following audit should return no rows.

```sql
SELECT b.tenant, b.window_id
FROM gateway_budget b LEFT JOIN gateway_attempt a
  ON b.tenant=a.tenant AND b.window_id=a.window_id
GROUP BY b.tenant,b.window_id,b.held,b.spent
HAVING b.held <> COALESCE(SUM(CASE WHEN a.used IS NULL THEN a.reserved ELSE 0 END),0)
    OR b.spent <> COALESCE(SUM(a.used),0);
```

The [event relay](../architecture/event_schema.md) publishes new settlements after migration. Run migrate before rolling out the updated gateway.
