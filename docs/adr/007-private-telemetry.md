# ADR-007 — Private telemetry

Accepted · 16 December 2026 · [Verification scope](../verification.md)

## Context and decision

Use explicit metadata allowlists and separate approved evaluation storage.

## Alternative and consequences

Full payload logging aids debugging but creates privacy risk. Correlation uses IDs and sanitized errors.

## Validation and review

Inject content and credential canaries and scan all default sinks. Reopen this record if the evidence contradicts the decision or its assumptions change.

17 December · Manual spans avoid automatic recording of exceptions, request headers, bodies and URL parameters. Root IDs originate in the gateway. Only trace context goes to the local mock. Application metrics have a private registry and an opt-in listener. Local Jaeger storage is volatile. See [measurement contract](../guides/observability.md).
