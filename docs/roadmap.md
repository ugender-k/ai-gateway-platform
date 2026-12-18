# Delivery status

| Capability | Verified scope | Remaining evidence |
|---|---|---|
| Request handling | Authenticated SDK calls, streaming, deadlines and disconnect recovery | Remote provider cancellation |
| Shared accounting | Redis admission, SQL reservations, settlement and replay tests | Cross-host failover and reconciliation drills |
| Model selection | [Offline pilot](../research/predictive.md) and calibrated prompt predictors | [Independent frozen evaluation](guides/gpu-results.md) |
| Agent | Strict tool validation and synthetic authorization cases | Real proposals on both model sizes |
| Latency | [Five paired trials](../research/results.md) plus burst and queue comparisons | Direct versus gateway vLLM and saturation under sustained load |
| Deployment | [Same-image Docker replacement](guides/replica-lifecycle.md) and process-level shared budgets | Version upgrades and orchestrated multi-host deployment |

The GPU campaign is on hold. It has no bearing on the local mock demo.
The [release candidate](release.md) keeps automatic model selection disabled.
Kubernetes, paid cloud infrastructure, semantic caching and online learning
remain optional extensions.
