# ADR-010 — Quota and ledger separation

Accepted · 16 December 2026 · [Verification scope](../verification.md)

## Context and decision

Use Redis for atomic short-term quotas and PostgreSQL for durable spending reservations.

## Alternative and consequences

Redis alone simplifies admission but can lose accounting state. Two stores require compensation and reconciliation.

## Validation and review

Race reservations across replicas and interrupt settlement. Reopen this record if the evidence contradicts the decision or its assumptions change.

17 December · The isolated Redis admission script passed a local concurrency exercise. It now runs in shared accounting mode before the SQL reservation. See [state ownership](../architecture/database_design.md).

## Generated-token budget decision · 17 December 2026

The budget tracks generated tokens. Every provider attempt needs its own committed max_tokens hold. Prompt tokens do not consume this budget. Charging total tokens would require a reliable prompt bound. GPU estimates and commercial price simulations remain separate. Redis charges the requested cap against short-term throughput. Only the durable ledger settles to verified completion usage. A missing count remains outstanding until confirmed, including interrupted streams.
