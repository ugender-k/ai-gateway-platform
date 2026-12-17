# Event delivery

## Target contract

Partition gateway.inference.v1 by request ID for per-request partition ordering. Use gateway.feedback.v1 for approved feedback and gateway.dlq.v1 for quarantined events. No global ordering assumption.

Required envelope fields are event_id, schema_version, event_type, occurred_at, request_id, trace_id and pseudonymous tenant_id. Add attempt_id, deployment_id, policy_version, prediction snapshot, units, measured usage, status and sanitized error code as appropriate. Distinguish unknown from zero. Preserve event IDs on replay.

Types include request.received, routing.decided, cache.checked, provider.failed, tokens.consumed, request.completed, request.failed and feedback.received. One terminal logical outcome per request. Never sum attempt usage twice from summary events.

Each consumer group commits its unique (projection, event_id) marker and projection update together before committing the Kafka offset. Retry transient failures with bounds. Persist poison-event metadata and original coordinates before advancing. Rebuild into a fresh projection version. Default analytics can lose unflushed events. Required accounting events originate in the ledger transaction through an outbox.

## Implemented scope

Shared accounting emits tokens.consumed for newly settled attempts, including confirmed zero usage. Unknown usage still holds the reservation and emits no consumption until settlement. Single-key mode has no ledger. Other lifecycle and feedback types above remain reserved. Traced chat requests use the gateway root trace ID as the request ID. Without export the request ID is only a correlation key.

The V2 migration adds gateway_outbox and gateway_usage. Re-run the operator migration in [accounting](../design/accounting.md) before switching writers. Existing V1 settlements are not backfilled. Retain canonical payloads for the full replay horizon. Do not compare all-time V1 balances to a post-migration projection.

## Local run

Use a dedicated, trusted loopback Kafka broker with gateway.inference.v1 and gateway.dlq.v1 created in advance. Set KAFKA_BOOTSTRAP_SERVERS and GATEWAY_DATABASE_URL in each worker shell. The workers use plaintext loopback Kafka for development. Run a single relay and a consumer in separate processes from the project root.

```sh
PYTHONPATH=src:. uv run --locked python -m services.event_worker relay
PYTHONPATH=src:. uv run --locked python -m services.event_worker consume --projection v1
```

The relay reads up to 100 outstanding events, closes the SQL transaction, publishes with all acknowledgements, then marks each acknowledged event published. The producer uses a ten-second message timeout. Lost acknowledgements and database operational failures trigger bounded retries. Restart a stopped worker after resolving persistent errors. A Kafka outage grows the outbox. Monitor pending count, oldest age and database capacity. No request waits for a broker.

A consumer commits its partition offset synchronously after the SQL transaction. On failure the worker exits to avoid skipping uncommitted records. Restart with the same projection name to resume. A new projection name such as v2 starts a separate group from the earliest retained record. Verify topic retention covers the desired history before rebuilding. Always filter totals to one version.

```sql
SELECT projection,tenant,window_id,COUNT(*) AS attempts,SUM(generated) AS spent
FROM gateway_usage WHERE projection='v1'
GROUP BY projection,tenant,window_id;

SELECT topic,COUNT(*),MIN(created_at)
FROM gateway_outbox WHERE published_at IS NULL GROUP BY topic;
```

Invalid payloads, mismatched request keys and noncanonical events are quarantined by source topic, partition and offset. A deterministic ID deduplicates the dead-letter record. The dead-letter envelope contains only coordinates, timestamp, schema, ID and a fixed reason. Never replay malformed input blindly. Inspect the original trusted outbox, restore any missing canonical data and replay the original event with its original ID. Keep the topic identity stable across the lifetime of the database.

## Verification

```sh
uv run --locked pytest -q tests/integration/test_events.py
PYTHONPATH=src:. uv run --locked python tests/smoke/kafka_smoke.py
bash tests/smoke/event_pipeline_smoke.sh
```

The first checks transaction rollback, lost acknowledgements, duplicate effects, abrupt exit and quarantine. The second uses a temporary SQL database and librdkafka’s mock broker when TEST_KAFKA_BROKERS is unset. The third needs Docker, redis-server, redis-cli and free loopback port 9092. It creates temporary Apache Kafka and PostgreSQL containers, tests both schemas, runs the two-replica check, then exercises the broker against a fresh PostgreSQL database. Cleanup targets only containers started by these scripts.
