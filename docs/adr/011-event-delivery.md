# ADR-011 — Event delivery

Accepted · 16 December 2026 · [Verification scope](../verification.md)

## Context and decision

Use at-least-once consumption and transactional deduplication. Use a durable outbox for required events.

## Alternative and consequences

In-memory publication can lose events. Broker guarantees alone do not cover database effects.

## Validation and review

Crash after database commit before offset commit and replay. Reopen this record if the evidence contradicts the decision or its assumptions change.

## 17 December · Local implementation

A settlement and its outbox row share a transaction. One publisher can redeliver after an uncertain ACK. A usage fact keyed by projection version and event ID is also the marker for that projection. The consumer checks the retained canonical event before applying the fact. Corrupt records create a metadata-only dead-letter outbox entry. Source offsets advance only after SQL commit. This trades additional reads and retention for a verifiable accounting path. See [event operations](../architecture/event_schema.md).
