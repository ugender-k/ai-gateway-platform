# AI Gateway & Observability Platform

[![Gateway checks](https://github.com/ugender-k/ai-gateway-platform/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/ugender-k/ai-gateway-platform/actions/workflows/checks.yml)
[![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB)](pyproject.toml)
[![License MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Latest release](https://img.shields.io/github/v/release/ugender-k/ai-gateway-platform)](https://github.com/ugender-k/ai-gateway-platform/releases/latest)

An OpenAI-compatible Python gateway for self-hosted inference. Stream chat completions, enforce shared token budgets across replicas and trace a request from admission through usage settlement.

**v0.1.0 · Local development release** · [Verification](docs/verification.md) · [MIT license](LICENSE)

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

On 200 synthetic prompts, Qwen2.5 1.5B AWQ scored 88 strict matches and 7B AWQ scored 197. A follow-up exposed sensitivity to answer formatting. The expanded workload is pending. See the [results and limitations](research/results.md) and [reproduction steps](docs/guides/profiling.md). No GPU savings have been established.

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

## Developer checks

```sh
make setup
make check
make smoke
```

These commands install locked dependencies, check formatting and types, run the test suite and verify streaming and telemetry on loopback. See [Contributing](CONTRIBUTING.md) for test conventions and [Security](SECURITY.md) for private reporting.

## Engineering guide

- [Requirements](docs/requirements.md) · [Architecture and decisions](docs/architecture/overview.md) · [Roadmap](docs/roadmap.md) · [Verification](docs/verification.md)
- [Request lifecycle](docs/architecture/system_design.md) · [API](docs/api_design.md) · [Routing](docs/design/routing_strategies.md) · [Reliability](docs/design/reliability.md) · [Security](docs/design/security.md)
- [Storage](docs/architecture/database_design.md) · [Events](docs/architecture/event_schema.md) · [Observability](docs/guides/observability.md) · [Deployment](docs/guides/deployment.md) · [Benchmarking](docs/guides/benchmarking.md)

## Research guide

- [Research questions](research/problem_formulation.md) · [Prior work](research/literature_review.md) · [Mathematical model](research/mathematical_model.md) · [Algorithms](research/routing_algorithms.md)
- [Datasets](research/datasets.md) · [Experimental design](research/experimental_design.md) · [Metrics](research/evaluation_metrics.md) · [Ablations](research/ablation_studies.md)
- [Results register](research/results.md) · [Validity limits](research/limitations.md) · [Report plan](research/technical_report.md)
