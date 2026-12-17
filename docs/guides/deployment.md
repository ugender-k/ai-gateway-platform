# Development environments

Apple Silicon local-first. Plan 2 cores and 1–2 GB for gateway plus mock. Add approximately 1–2 GB for state, 1.5–3 GB for Kafka and 2–4 GB for dashboards when active. These are planning estimates. Measure container limits and memory pressure before full-stack runs.

Use Compose profiles for core, state, telemetry and observability. Validate ARM64 images and publish only local ports. Remote vLLM is optional and one model is resident at a time. Confirm GPU memory, model revision, quantization and context settings before profiling.

For deployment validation, exercise two replicas locally with kind or k3d. Test readiness, draining and replica consistency before cloud consideration. A first cloud sizing experiment could use 1–2 vCPU and 1–2 GB per gateway replica with the existing GPU. No approved paid deployment.

## Native mock deployment

Run uv sync --python 3.12 first. For local mock development use two terminals in the project root. Start the mock in the first.

```sh
uv run uvicorn services.mock_provider:app --host 127.0.0.1 --port 8001 --no-access-log
```

In the second terminal, use an exported local key shared only with your calling client. For example start the gateway in the background in the client shell.

```sh
export GATEWAY_KEY="$(openssl rand -hex 32)"
uv run uvicorn --app-dir src ai_gateway.main:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log &
gateway_pid=$!
# After readiness succeeds
uv run python tests/smoke/sdk_smoke.py
kill "$gateway_pid"
```

The operator can set MOCK_DELAY_MS, MOCK_CHUNK_DELAY_MS (between streaming chunks), MOCK_STATUS, MOCK_MALFORMED=1 or MOCK_TOKENS (non-streaming usage only) before mock startup. Use default settings for smoke tests. Set REQUEST_TIMEOUT in seconds and BODY_LIMIT in bytes on the gateway. Native processes read exported environment variables only.

## Optional remote vLLM

Use native gateway startup with PROVIDER=vllm, UPSTREAM_URL set to the authorized HTTPS base ending in /v1 and UPSTREAM_MODEL equal to the served model name. Supply UPSTREAM_KEY securely if required, distinct from GATEWAY_KEY. Do not run the mock-only smoke against remote inference. Use the README curl example with synthetic data and verify resolved model and usage. Transport proxies and redirects are disabled. Compose is deliberately mock-only to avoid accidental remote calls. Native execution defaults to one attempt. Compose allows a second attempt for connection failures. See [limits](../design/reliability.md).
