#!/usr/bin/env bash
# Isolate the incident from any existing gateway on port 8000.
set -euo pipefail
export GATEWAY_KEY="$(openssl rand -hex 32)"
export MOCK_STATUS=503 MOCK_DELAY_MS=0 MOCK_MALFORMED=0 MAX_ATTEMPTS=1
project="gateway-observe-$(openssl rand -hex 5)"
stack=(docker compose -p "$project" -f compose.yaml -f compose.monitoring.yaml -f tests/fixtures/compose.incident.yaml)
trap '"${stack[@]}" down -v' EXIT
"${stack[@]}" up --build --wait --wait-timeout 120
uv run --locked python tests/smoke/observability_check.py
