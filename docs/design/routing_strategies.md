# Routing policy lifecycle

Static routing maps aliases or pins deterministically to one configured deployment. The execution policy adds bounded fallback only when explicitly permitted. Separate logical model, provider and deployment revision. Round robin and weighted choice distribute eligible traffic but do not predict task success.

The experimental policy filters by permissions, capability, context, privacy, health, capacity and spending. Evaluate evidence thresholds using a local versioned snapshot. Rank eligible candidates by expected GPU demand, then latency and stable ID. Atomically reserve before dispatch. Re-evaluate on a reservation race within the deadline. Record rejection reasons and policy version without content.

For cold starts, a strict policy rejects insufficient evidence. Use approved offline evaluations to populate estimates. Never label uncalibrated defaults as measured. See [model](../../research/mathematical_model.md) and [comparators](../../research/routing_algorithms.md).

## Local routing evaluation

The pure selector takes an immutable policy, pre-dispatch facts and candidate snapshots. It rejects unauthorized, unsupported, stale, capacity-constrained, over-budget and statistically infeasible deployments. It records the first failed condition per candidate. Ranking uses mean estimated demand, then latency upper bound, then deployment ID. An empty set never falls back to an arbitrary model.

For experimental replica routing, inject a ReplicaPool into create_app. The operator owns provider clients and supplies fresh model-specific input token counts, policy-compatible evidence, revision, health and capacity. One Admission instance belongs to each replica. Only replicas matching the authorized model and revision can participate. Cross-model selection is offline only. The selector runs again before each eligible retry. The shared budget read is advisory. The existing atomic hold remains authoritative. Since all replicas use the same generated-token hold, an exhausted tenant budget rejects the request rather than trying another replica. An empty pool returns 503 no_feasible_deployment. Request bodies cannot select upstream URLs or supply estimates.

The statistical helper uses Wilson lower endpoints with z=1.96 for correctness among valid outcomes and reliability among all arrivals. At least 59 comparable observations are required. Under independent draws the sample maximum covers the population P95 with probability at least 1 − 0.95^n. This conservative bound can reject otherwise useful deployments. Sparse or entirely invalid strata produce no evidence. These assumptions do not cover drift or simultaneous selection. The fixture thresholds are illustrative.

Exact reuse is disabled by default. Set MOCK_CACHE_ENTRIES between 1 and 1024 for the static, local-key mock only. The sole public allowlisted message is one user message with text ping, temperature zero, no stream. Shared accounting, real providers and replica routing bypass this demonstration. The cache uses a process-random keyed digest over the caller scope, policy, model revision and canonical request. Stored responses must finish normally and fit 64 KiB. Entries expire after 60 seconds or earlier LRU eviction. Hits return a fresh request ID and X-Gateway-Cache: hit. Their usage is historical. Cache counters are separate from generated tokens. Do not expand the allowlist without a data and quota policy.

## Measured load constraints

The [scheduler control study](../../research/capacity.md#scheduler-controls-at-32-clients) treats model revision, server sequence limit and workload as separate dimensions. The offline screen checks every measured trial against an illustrative first-content deadline before ranking observed load points. A point outside the measurements remains unknown. Keep this experiment separate from runtime admission until mixed traffic, arrival bursts and production deadlines are validated.
