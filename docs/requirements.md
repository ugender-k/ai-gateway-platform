# Product requirements

Fixed model selection forces each application to manage provider differences, failure recovery and inference economics. Application developers need a stable call interface. Operators need to explain attempts and spending. Researchers need comparable model outcomes for the same requests.

## Product increments

1. **Engineering MVP.** An OpenAI SDK client can discover and invoke a permitted model through a local mock or remote vLLM. Support non-streaming first, then SSE, cancellation, deadlines, bounded concurrency, failure handling and basic metrics. No GPU or external account required for local tests.
2. **Platform.** Add durable tenant accounting, Redis quotas, replayable Kafka telemetry, dashboards, empirical constrained routing, exact caching, evaluation and agent integration. Include optional provider adapters only with contract fixtures and explicit scope. Demonstrate replica behavior locally.
3. **Research extensions.** Test semantic cache correctness, bandits, global allocation and cascades only after simpler controls. Multi-region operations, a billing product and provider breadth are outside the core deliverable.

## Acceptance principles

A caller can distinguish policy rejection, upstream failure and incomplete output. Operators can attribute attempts without retaining content. Researchers report coverage alongside quality and cost. A failed performance hypothesis is an acceptable finding. Silent constraint relaxation, unaccounted duplicate spend and cross-tenant data exposure are unacceptable.

See [measurement rules](guides/benchmarking.md) and [verification scope](verification.md).
