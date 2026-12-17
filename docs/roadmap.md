# Roadmap

The [verification report](verification.md) lists completed checks and their limits. The default release uses a static route and a local mock. Shared accounting and monitoring are optional.

| Capability | Next evidence needed |
|---|---|
| Model routing | Compare paired quality, time to first token and throughput on both GPU profiles. Evaluate against fixed models and a matched-cost random policy. |
| Predictive selection | Calibrate success estimates on held-out data and report failure coverage and decision latency. |
| Agent integration | Validate tool schemas, tenant boundaries and task outcomes in isolated runs. |
| Capacity and reliability | Repeat controlled load and failure experiments with confidence intervals and cache ablations. |
| Deployment | Demonstrate rolling updates, draining and replica loss under shared limits. |

Review the [measurement protocol](guides/benchmarking.md) and [research limitations](../research/limitations.md) before interpreting performance targets.
