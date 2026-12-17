# ADR-005 — Async execution

Accepted · 16 December 2026 · [Verification scope](../verification.md)

## Context and decision

Use a lifespan-managed HTTPX async client with bounded pools and explicit deadlines.

## Alternative and consequences

Per-call clients simplify ownership but lose pooling. Shared pools need cleanup and isolation limits.

## Validation and review

Check connection reuse, saturation and shutdown under cancellation. Reopen this record if the evidence contradicts the decision or its assumptions change.

17 December · A direct ASGI boundary avoids a buffering intermediary. One task owns inference and delivery while another observes disconnects after body parsing. See [execution policy](../design/reliability.md) for cancellation and attempt limits.
