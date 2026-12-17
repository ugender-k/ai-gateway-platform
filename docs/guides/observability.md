# Measurement contract

Trace admission, cache, routing, each attempt, forwarding and settlement under one logical request. Use a monotonic clock for durations. Record gateway receive, route start/end, dispatch, first upstream content, first forwarded content and completion separately. Do not sum overlapping spans or subtract independent P95s to infer overhead.

TTFT ends at first content, excluding role-only events. TPOT is elapsed first-to-last token time divided by output tokens minus one when at least two token timestamps exist. Inter-token latency requires token timestamps. Label chunk timing separately.

Dashboard groups cover traffic, concurrency, latency quantiles, provider errors and availability, retry and breaker state, TTFT, TPOT, throughput, cache hit ratio, costs by provider, prediction error, Kafka lag and dropped events. Keep labels bounded to configured dimensions. Request IDs belong in protected traces. Verify measured totals against deterministic mock traffic.

## Local incident walkthrough

Use the automated check from the project root with Docker Desktop and uv. It creates a dedicated Compose project with a temporary key and a mock that returns 503. Ports 18080, 3000, 9090 and 16686 must be free. The original port 8000 stack is left alone. The script checks Grafana dashboard provisioning, runs every panel expression against Prometheus and looks for the gateway and mock spans under one Jaeger trace. It removes the test project and its volumes on exit.

```sh
bash tests/smoke/observability_smoke.sh
```

For interactive exploration instead, use the ordinary local project. Keep its original exported key if it is already running. For a new project generate a temporary key as in the README.

```sh
docker compose -f compose.yaml -f compose.monitoring.yaml up --build --wait
uv run --locked python tests/smoke/sdk_smoke.py
```

- Open [Grafana](http://127.0.0.1:3000/d/gateway-local) for the eight panels. Anonymous access is read-only. Use only on a trusted local machine.
- Check [Prometheus targets](http://127.0.0.1:9090/targets) for the gateway. The scrape interval is five seconds. Histograms need samples across scrapes, so send more traffic after the first scrape.
- Open [Jaeger](http://127.0.0.1:16686) and search by X-Request-ID. The local in-memory store is capped at 5,000 traces. The gateway and mock export independently, so the mock span can appear later.

### Diagnose an upstream failure

In a disposable interactive project, recreate the mock with a 503 response. The first command temporarily changes all mock completions. The final command restores normal status.

```sh
MOCK_STATUS=503 docker compose -f compose.yaml -f compose.monitoring.yaml up -d --wait mock
curl -si http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer $GATEWAY_KEY" -H 'Content-Type: application/json' \
  -d '{"model":"gateway-default","messages":[{"role":"user","content":"ping"}]}'
MOCK_STATUS=200 docker compose -f compose.yaml -f compose.monitoring.yaml up -d --wait mock
```

Look for provider_unavailable on the chat counter, one failure on the attempt counter and no retry. The provider.attempt span should be the parent of mock.generate. A healthy scrape only confirms that metrics are reachable. A 503 with zero attempts can instead be local overload or an open breaker. An HTTP 200 with incomplete_stream means the stream had already committed when it failed.

```sh
docker compose -f compose.yaml -f compose.monitoring.yaml down
```

## Boundaries and measurements

Only the exact chat path contributes to request counters, including authentication errors. Request duration includes cleanup. Attempts start after admission. The attempt span includes downstream delivery. The upstream first-content measurement is taken after the first nonempty text delta is decoded. Forwarded time ends after its ASGI send. Neither is a client display measurement. Generated-token throughput reflects observed usage, excluding unknown counts. Durable accounting remains authoritative.

Native GATEWAY_METRICS_PORT defaults to zero, disabling the listener. The overlay binds 9100 inside the container network only. GATEWAY_TRACE_ENDPOINT and MOCK_TRACE_ENDPOINT are optional OTLP HTTP receivers. No prompts, raw errors, keys, user labels or request IDs are included in metric labels. The gateway starts a fresh trace and only propagates it to the mock. Counts reset per worker restart. Batch export is best effort. No durable trace retention is claimed.

The dashboard covers request outcomes, attempts and retries, active and waiting chats, breaker and scrape health, duration quantiles, first content, admission wait and token throughput. Cache and prediction metrics await their mechanisms. Kafka lag, exporter loss, price estimates and token-level timing are not measured by these panels.

Without Docker, run the loopback check. It receives and decodes actual OTLP protobuf traffic and scrapes the metrics listener. It does not start Grafana or Jaeger.

```sh
uv run --locked python tests/smoke/telemetry_smoke.py
```
