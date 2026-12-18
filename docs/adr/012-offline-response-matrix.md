# ADR-012 — Offline response matrix

Accepted · 16 December 2026 · [Verification scope](../verification.md)

## Context and decision

Profile one model at a time on the available GPU and compare policies on paired outcomes.

## Alternative and consequences

Simultaneous live routing needs additional capacity. Replay cannot reproduce policy-induced queues.

## Validation and review

Blind routing to outcomes and separately test load effects. Reopen this record if the evidence contradicts the decision or its assumptions change.

17 December · See [routing policy](../design/routing_strategies.md) and [pilot results](../../research/results.md). The scan tied the task rule. Keep the static default until measured evidence supports a change.

18 December · The [VM pilot](../../research/vm_pilot.md) shows why the matrix must retain strict and normalized flags separately. Report request share alongside token share and validate rules independently before deployment.
