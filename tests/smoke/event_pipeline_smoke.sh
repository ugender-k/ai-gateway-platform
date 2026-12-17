#!/usr/bin/env bash
# Disposable local Kafka and PostgreSQL. Never attach to an existing service.
set -euo pipefail
unset TEST_LEDGER_URL TEST_KAFKA_BROKERS
id="$(docker run --rm -d -p 127.0.0.1:9092:9092 apache/kafka:3.9.1)"
trap 'docker stop "$id" >/dev/null' EXIT
topics() {
  docker exec "$id" /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 "$@"
}
for i in {1..60}; do
  if topics --list >/dev/null 2>&1; then break; fi
  sleep 1
done
for name in gateway.inference.v1 gateway.dlq.v1; do
  topics --create --topic "$name" --partitions 2 --replication-factor 1
done
TEST_KAFKA_BROKERS=127.0.0.1:9092 bash tests/smoke/postgres_smoke.sh --with-kafka
