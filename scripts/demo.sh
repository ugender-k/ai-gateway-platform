#!/usr/bin/env bash
# Isolated processes on ephemeral ports. No existing gateway or secrets needed.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH=src:. PYTHONUNBUFFERED=1
unset TEST_LEDGER_URL
uv sync --locked --python 3.12
echo '[1/4] OpenAI SDK, terminal stream marker and disconnect recovery'
uv run --locked python tests/smoke/tcp_smoke.py
echo '[2/4] Trace a provider outage and check telemetry privacy'
uv run --locked python tests/smoke/telemetry_smoke.py
echo '[3/4] Race two replicas for a single reservation'
uv run --locked python tests/smoke/accounting_smoke.py
echo '[4/4] Drain, kill and replace gateway processes'
uv run --locked python -m tests.smoke.lifecycle_smoke
echo 'All four checks passed on local mock infrastructure.'
