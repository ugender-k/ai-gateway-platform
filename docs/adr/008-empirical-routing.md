# ADR-008 — Empirical routing

Accepted · 16 December 2026 · [Verification scope](../verification.md)

## Context and decision

Apply hard eligibility and evidence thresholds before minimizing estimated resource demand. Reject an empty set.

## Alternative and consequences

Weighted-only scoring can trade away mandatory requirements. Conservative bounds reduce coverage.

## Validation and review

Test every exclusion reason and compare against matched random allocation. Reopen this record if the evidence contradicts the decision or its assumptions change.

17 December · See [routing policy](../design/routing_strategies.md) and [pilot results](../../research/results.md). The scan tied the task rule. Keep the static default until measured evidence supports a change.
