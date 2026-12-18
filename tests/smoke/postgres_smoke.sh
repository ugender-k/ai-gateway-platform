#!/usr/bin/env bash
# Run from the project root. Ephemeral loopback database, never a configured DB.
set -euo pipefail
export POSTGRES_PASSWORD="$(openssl rand -hex 32)"
id="$(docker run --rm -d -e POSTGRES_PASSWORD -p 127.0.0.1::5432 postgres:18)"
trap 'docker stop "$id" >/dev/null' EXIT
port="$(docker port "$id" 5432/tcp | cut -d: -f2)"
for i in {1..60}; do
  if docker exec "$id" pg_isready -h 127.0.0.1 -U postgres >/dev/null; then break; fi
  sleep 1
done
docker exec "$id" pg_isready -h 127.0.0.1 -U postgres
export TEST_LEDGER_URL="postgresql+asyncpg://postgres:$POSTGRES_PASSWORD@127.0.0.1:$port/postgres"
uv run --locked pytest -q tests/integration/test_ledger.py tests/integration/test_events.py tests/integration/test_guardrails.py
PYTHONPATH=src:. uv run --locked python tests/smoke/accounting_smoke.py

if [[ "${1:-}" == --with-kafka ]]; then
  docker exec "$id" createdb -U postgres kafka_smoke
  PYTHONPATH=src:. uv run --locked python tests/smoke/kafka_smoke.py --scratch-postgres
fi
