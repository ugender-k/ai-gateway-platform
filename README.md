# MeterLatch

**Route intelligently. Measure everything. Fail safely.**

[Interactive benchmarks and recorded demo](https://ugender-k.github.io/ai-gateway-platform/)

[![Gateway checks](https://github.com/ugender-k/ai-gateway-platform/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/ugender-k/ai-gateway-platform/actions/workflows/checks.yml)
[![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB)](pyproject.toml)
[![License MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Latest release](https://img.shields.io/github/v/release/ugender-k/ai-gateway-platform)](https://github.com/ugender-k/ai-gateway-platform/releases/latest)

An OpenAI-compatible Python gateway for self-hosted inference. Stream chat completions, enforce shared token budgets across replicas and trace a request from admission through usage settlement.

[Engineering report](research/technical_report.md) · [Verification](docs/verification.md) · [MIT license](LICENSE)

## Measured results

| Question | Observation | Boundary |
|---|---|---|
| What did the gateway add? | **3.556 ms** median trial P95 of paired elapsed-time differences | 60,000 successful pairs, 40 requests/s per path, local mock |
| Can replicas exceed a shared budget? | One dispatch from 20 competing requests | Controlled reservation race with a single available reservation |
| How did the pilot perform? | 219/240 normalized matches versus 224/240 for fixed 7B | Offline pilot missed the two-point margin. Static routing remains enabled. |
| How did the frozen policy perform on 600 new prompts? | **549/600 (91.50%)** versus 545/600 for fixed 7B and 484/600 for matched random routing | Offline replay of paired Qwen2.5 AWQ outputs. The paired 95% interval was −0.833 to +2.167 percentage points versus 7B. |
| What did real inference add to the comparison? | All 80 direct/via-gateway pairs completed. Paired P95 overhead ranged from **34.99 to 56.59 ms** | 20 pairs per model and mode. All four estimates exceeded the 20 ms target. |

### [Independent GPU evaluation](https://ugender-k.github.io/ai-gateway-platform/#holdout)

The frozen predictor sent 188 of 600 requests (31.33%) to 1.5B, all from the 200 sentiment cases. Both math workloads and GSM8K stayed on 7B. With the same number of small calls, random assignment produced 65 fewer normalized matches. The lower confidence bound cleared the −2 percentage point margin, while the interval includes zero. The numeric GSM8K scoring check gave 552 versus 548 matches.

Pricing small and large requests at one and two simulated units reduced the total from 1,200 to 1,012 (15.67%). Both policies generated 49,299 tokens. Actual GPU savings remain unmeasured. Each model completed six authorized tool lookups and correctly denied two requests. These 16 cases check basic behavior only.

![Gateway latency by trial](research/figures/sustained.svg)

## Run the failure demo

With uv, Python 3.12, redis-server and redis-cli available on a Unix host,
run from the repository root.

```bash
bash scripts/demo.sh
```

The demo starts isolated processes on loopback. It checks streaming and
disconnect recovery, correlates a provider failure across traces, races
two replicas for a shared budget and kills a worker during generation.
[Download the recorded run](docs/demo.html) and open it locally to replay
the terminal output. No GPU, Docker daemon or external key is required.

The default Docker Compose stack runs on a CPU with a deterministic mock provider. You can connect a vLLM endpoint, enable [shared accounting](docs/design/accounting.md) or add [monitoring](docs/guides/observability.md) independently.

## Architecture

```mermaid
flowchart TD
    A[OpenAI SDK] --> B[Authentication and admission]
    B --> C[Routing and attempt policy]
    C --> D[Mock or vLLM]
    D --> E[Stream or JSON response]
    B -. Rate limits .-> F[(Redis)]
    B -. Reserve .-> G[(PostgreSQL)]
    E -. Settle .-> G
    G --> H[Outbox relay]
    H --> I[Kafka]
    I --> J[Usage projection]
    I --> K[Quarantine and DLQ]
```

Dashed edges show optional shared accounting. The outbox lets the gateway record usage with settlement and deliver events asynchronously. Consumers deduplicate replayed events. See [failure handling](docs/design/reliability.md) and [event semantics](docs/architecture/event_schema.md).

## Routing experiment

Can a smaller model serve some requests while preserving quality and reducing GPU demand? The default route stays static and caching is off. The [experimental selector and exact cache](docs/design/routing_strategies.md) have a narrower scope.

In an exploratory comparison on the full [600-prompt VM pilot](research/vm_pilot.md), Qwen2.5 7B AWQ scored 553 normalized matches. A task rule matched that score while moving 200 requests to 1.5B. Those requests accounted for only 0.81% of baseline output tokens. That comparison reused the full workload. The [held-out routing comparison](research/predictive.md) above uses only the 240 evaluation cases. GPU savings remain unproven. See the [profiling guide](docs/guides/profiling.md).

## Local mock quick start (single key, no accounting)

With Python 3.12, uv and Docker Compose, run from the project root in one shell. The generated key is temporary. Compose starts a private mock and publishes the gateway only on loopback.

```sh
export GATEWAY_KEY="$(openssl rand -hex 32)"
docker compose up --build --wait
curl -fsS http://127.0.0.1:8000/readyz
curl -fsS -H "Authorization: Bearer $GATEWAY_KEY" http://127.0.0.1:8000/v1/models
curl -fsS http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer $GATEWAY_KEY" -H 'Content-Type: application/json' \
  -d '{"model":"gateway-default","messages":[{"role":"user","content":"ping"}]}'
uv sync --locked --python 3.12
uv run python tests/smoke/sdk_smoke.py
docker compose down
```

The expected text is OK. The alias resolves to mock-text. The mock reports synthetic usage, never a benchmark. See [deployment](docs/guides/deployment.md) for native processes and remote vLLM configuration, and [API](docs/api_design.md) for supported fields.

## Stream a completion

Use the same shell and key as the quick start. Run before teardown or restart with the first command. The optional delay makes individual events visible. The smoke now exercises both modes.

```sh
MOCK_CHUNK_DELAY_MS=300 docker compose up --build --wait --wait-timeout 90
curl -sS -N http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer $GATEWAY_KEY" -H 'Content-Type: application/json' \
  -d '{"model":"gateway-default","stream":true,"messages":[{"role":"user","content":"ping"}]}'
uv run --locked python tests/smoke/sdk_smoke.py
```

Expect O, K, a stop chunk and a final `data: [DONE]`. A truncated stream is incomplete even with HTTP 200. See the [streaming guide](docs/design/streaming.md).

To stop the streaming example, run `docker compose down`.

## Developer checks

```sh
make setup
make check
make smoke
```

These commands install locked dependencies, check formatting and types, run the test suite and verify streaming and telemetry on loopback. See [Contributing](CONTRIBUTING.md) for test conventions and [Security](SECURITY.md) for private reporting.

## Engineering guide

- [Requirements](docs/requirements.md) · [Architecture and decisions](docs/architecture/overview.md) · [Verification](docs/verification.md)
- [Request lifecycle](docs/architecture/system_design.md) · [API](docs/api_design.md) · [Routing](docs/design/routing_strategies.md) · [Reliability](docs/design/reliability.md) · [Security](docs/design/security.md)
- [Storage](docs/architecture/database_design.md) · [Events](docs/architecture/event_schema.md) · [Observability](docs/guides/observability.md) · [Deployment](docs/guides/deployment.md) · [Benchmarking](docs/guides/benchmarking.md)

## Research guide

- [Research questions](research/problem_formulation.md) · [Prior work](research/literature_review.md) · [Mathematical model](research/mathematical_model.md) · [Algorithms](research/routing_algorithms.md)
- [Datasets](research/datasets.md) · [Experimental design](research/experimental_design.md) · [Metrics](research/evaluation_metrics.md) · [Ablations](research/ablation_studies.md)
- [Results register](research/results.md) · [Validity limits](research/limitations.md) · [Technical report](research/technical_report.md)
