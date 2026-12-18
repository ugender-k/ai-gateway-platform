# Architecture baseline

Design baseline · 16 December 2026. See the [verification report](../verification.md) for implementation status.

| ID | Decision |
|---|---|
| A1 | Python modular monolith |
| A2 | Own provider abstraction and router |
| A3 | Mock HTTP server and remote vLLM first |
| A4 | Engineering MVP before distributed dependencies |
| A5 | Route to deployments, keep model identity separate |
| A6 | First intelligent policy minimizes empirical expected cost among feasible deployments |
| A7 | Primary objective is self-hosted GPU resource consumption |
| A8 | Separate simulated commercial API economics |
| A9 | GSM8K and SST-2 first, SWE workloads later |
| A10 | Sequential profiling and offline response matrix |
| A11 | Cost-matched random mixture is mandatory |
| A12 | Introduce Redis, Kafka and Kubernetes progressively |
| A13 | Defer ClickHouse, semantic caching, bandits and global optimization |
| A14 | Maintain engineering docs, ADRs and research evidence |

## Planned boundaries

```mermaid
flowchart TD
    C[SDK or agent] --> G[API and admission]
    G --> R[In-process routing]
    R --> E[Attempt manager]
    E --> M[Mock HTTP server]
    E --> V[Remote vLLM]
    G -. Shared quotas .-> S[(Redis)]
    G -. Durable reservations .-> P[(PostgreSQL)]
    E -. Lifecycle events .-> K[Kafka]
    K --> W[Idempotent consumers]
    W --> D[(Analytics)]
    D --> F[Offline evaluation]
    F -. Reviewed policy snapshot .-> R
    E -. Metrics and spans .-> O[Prometheus and trace backend]
    O --> B[Grafana]
```

Solid inference paths begin locally. Shared accounting and monitoring are optional. Optional tenant ratings are stored locally in SQL. Offline learning from ratings is planned. A cache hit may bypass inference after authorization. The gateway owns the data plane. Configuration and approved artifacts are versioned snapshots. Training never runs inside a request.

## Decision records

- [ADR-001 · Modular monolith](../adr/001-modular-monolith.md)
- [ADR-002 · OpenAI API subset](../adr/002-openai-api-subset.md)
- [ADR-003 · Provider contracts](../adr/003-provider-contracts.md)
- [ADR-004 · Deployment routing](../adr/004-deployment-routing.md)
- [ADR-005 · Async execution](../adr/005-async-execution.md)
- [ADR-006 · Streaming commitment](../adr/006-streaming-commitment.md)
- [ADR-007 · Private telemetry](../adr/007-private-telemetry.md)
- [ADR-008 · Empirical routing](../adr/008-empirical-routing.md)
- [ADR-009 · Inference economics](../adr/009-inference-economics.md)
- [ADR-010 · Quota and ledger separation](../adr/010-quota-and-ledger-separation.md)
- [ADR-011 · Event delivery](../adr/011-event-delivery.md)
- [ADR-012 · Offline response matrix](../adr/012-offline-response-matrix.md)
- [ADR-013 · Controlled agent](../adr/013-controlled-agent.md)

## Implementation

Start with [gateway foundations](gateway_foundations.md). The runtime lives in `src/ai_gateway/`. Separate processes live in `services/`, monitoring assets in `infrastructure/` and offline replay and profiling tools in `benchmarks/`. See the [contribution guide](../../CONTRIBUTING.md) for test organization.
