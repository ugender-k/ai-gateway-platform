# ADR-003 — Provider contracts

Accepted · 16 December 2026 · [Verification scope](../verification.md)

## Context and decision

Provider schemas differ. Translate validated domain requests and normalize results in adapters we own.

## Alternative and consequences

Opaque pass-through is simpler but leaks provider semantics. Preserve provider metadata separately when needed.

## Validation and review

Run the same success and failure fixtures against every adapter. Reopen this record if the evidence contradicts the decision or its assumptions change.
