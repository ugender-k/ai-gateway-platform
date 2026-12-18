# v0.2.0 release candidate

**Draft for review.** The current development work builds on v0.1.0.
This document does not create a tag or change the installed package version.

## Changes for operators

- Compare direct and gateway paths with paired fixed-rate traffic. Use the
  [benchmark guide](guides/benchmarking.md) to reproduce scheduling and
  timing checks or inspect the [recorded evidence](../research/results.md).
- Enable input screening or buffered input/output screening explicitly.
  Full screening rejects streaming before dispatch. See [security](design/security.md).
- In shared mode, apply the additive ledger migrations including V3 before
  enabling feedback. Verify a tenant-scoped rating retry against a disposable
  database. See [accounting](design/accounting.md) and the [API](api_design.md).
- Use the optional LangGraph client for one authorized read-only lookup.
  The [agent decision](adr/013-controlled-agent.md) defines the trust boundary.
- Rehearse container replacement and budget enforcement using the
  [replica guide](guides/replica-lifecycle.md). A provider outage can coexist
  with a successful readiness probe.

## Release decision

The default configuration remains a static route to a deterministic mock.
The predictor missed the proposed quality margin. No GPU savings claim is
supported. The independent GPU campaign is pending. The CPU results can
be reviewed separately from that campaign.

Before tagging, recheck the candidate commit in CI, verify a clean checkout
against the quick start, review all public figures and change the package
version and lock metadata together. Publish only after explicit approval.
For rollback, restore the prior application image and configuration,
disable the optional features, retain ledger history and reconcile uncertain
usage before releasing holds. Avoid destructive schema rollback.
