# ADR-002 — OpenAI API subset

Accepted · 16 December 2026 · [Verification scope](../verification.md)

## Context and decision

Existing SDK clients need predictable behavior. Document and validate a narrow versioned chat and model-listing contract.

## Alternative and consequences

Full compatibility increases test surface. Reject unsupported features explicitly and expand for concrete client needs.

## Validation and review

Exercise supported SDK calls and unsupported parameters. Reopen this record if the evidence contradicts the decision or its assumptions change.

See [Streaming](../design/streaming.md) for framing, evidence and remaining limitations.
