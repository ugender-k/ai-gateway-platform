# ADR-001 — Modular monolith

Accepted · 16 December 2026 · [Verification scope](../verification.md)

## Context and decision

An extra routing RPC adds latency and a failure dependency. Keep typed modules in one Python process and split asynchronous workers later.

## Alternative and consequences

Independent services offer isolation but increase operational cost. Revisit on measured contention or independent scaling needs.

## Validation and review

Profile routing CPU and event-loop lag under load. Reopen this record if the evidence contradicts the decision or its assumptions change.
