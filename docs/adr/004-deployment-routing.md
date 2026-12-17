# ADR-004 — Deployment routing

Accepted · 16 December 2026 · [Verification scope](../verification.md)

## Context and decision

An alias resolves to a policy. A deployment binds model revision, provider, endpoint and serving configuration. Keep pinned models pinned.

## Alternative and consequences

Model-only selection hides endpoint load and cost. Registry snapshots require versioning.

## Validation and review

Test two deployments of one model with different health and capabilities. Reopen this record if the evidence contradicts the decision or its assumptions change.
