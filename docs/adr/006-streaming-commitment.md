# ADR-006 — Streaming commitment

Accepted · 16 December 2026 · [Verification scope](../verification.md)

## Context and decision

Buffer only as needed to validate framing. After response commitment, terminate failed streams without replacement or a false success marker.

## Alternative and consequences

Transparent continuation risks incoherent output. The client must handle incomplete streams.

## Validation and review

Disconnect before headers, after first content and during finalization. Reopen this record if the evidence contradicts the decision or its assumptions change.

See [Streaming](../design/streaming.md) for framing, evidence and remaining limitations.

17 December · A direct ASGI boundary avoids a buffering intermediary. One task owns inference and delivery while another observes disconnects after body parsing. See [execution policy](../design/reliability.md) for cancellation and attempt limits.
