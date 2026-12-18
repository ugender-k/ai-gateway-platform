# Replica lifecycle on loopback

Run from the repository root on a Unix host with Python 3.12, uv,
redis-server and redis-cli. No service credentials are needed.

```bash
PYTHONPATH=src:. uv run --locked python -m tests.smoke.lifecycle_smoke
```

The harness starts its own mock, Redis and Uvicorn processes. It passes a
temporary SQLite database to each gateway through a test factory. It sends
signals only to its own child processes. Each new process must answer
`/readyz` before use. Client requests target specific replicas directly.

1. Terminate the first replica after a stream starts. The peer must remain
   ready, the original client must receive the terminal event and two tokens
   must settle before exit.
2. Start a replacement. Spend one token on the peer, then kill the idle peer.
   A request reserving ten tokens against nine remaining must return 429.
   Confirm zero outstanding reservations and Redis leases at this checkpoint.
3. Kill a fourth process after it sends a stream frame. Eight reserved tokens
   remain held because final usage is unknown. The survivor must refuse a
   reservation for two when only one is available.
4. Kill the upstream. A one-token request must return 503. A failed connection
   releases its own reservation. The earlier eight-token hold remains intact.
   Readiness stays 200 because the gateway itself is still accepting requests.

After a real interruption, use the [accounting workflow](../design/accounting.md)
to reconcile ambiguous usage. A lease expiring cannot establish zero usage.
Monitor provider failures separately from readiness.

These tests exercise same-version process replacement and shared budget state.
They do not cover load balancer deregistration, a new binary, container
orchestration, distributed PostgreSQL failover or recovery of unknown usage.
The separate PostgreSQL smoke exercises a disposable database in CI.

## Container replacement in CI

After Compose builds the mock stack, the Local HTTP smoke step runs
`uv run --locked python tests/smoke/container_rollout.py` with the same
temporary GATEWAY_KEY. It uses the built gateway image on a separate random
Docker network with ephemeral loopback ports. The test starts a delayed
mock and two replicas, sends SIGTERM during streaming, checks that the
peer serves a completion before the old process exits, and requires the
terminal stream event. It then starts a fresh replica and verifies it again
after killing its peer. Cleanup targets only the test containers and network.
This checks a single-key, same-image replacement. The shared-budget test
above separately exercises the ledger.
