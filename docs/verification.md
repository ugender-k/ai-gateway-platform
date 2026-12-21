# Verification scope

The default deployment uses local mock inference. The optional accounting and monitoring stacks require separate startup. Local checks and hosted CI cover different configurations. The sustained mock benchmark and the serial GPU trials measure different workloads.

| Check | Evidence | Limits |
|---|---|---|
| Automated suite | 182 passing tests locally | Includes a simulated streaming server for VM tooling |
| Streaming | With 500 ms artificial spacing, three SDK events arrived at 9.50, 508.96 and 1010.70 ms. Saturation returned 503 with zero attempts. A new call succeeded after disconnect. | One local TCP sample. Remote cancellation remains unverified. |
| Shared accounting | Two replicas, 20 competing requests, one dispatch, one generated token charged, zero outstanding holds or leases | Local integration run |
| Event delivery | Applied, duplicate and quarantined outcomes. Four generated tokens after replay and one DLQ acknowledgement. | Single-broker setup |
| Monitoring | Local incident smoke reported complete | No independent performance measurements |
| Routing | [Paired evidence and simulated replay](../research/results.md) | No demonstrated GPU savings or quality guarantee |
| Sustained arrivals | 60,000 successful pairs across five trials, 3.556 ms median paired P95 | Local mock, single key, static route |
| Container replacement | [CI on PR #7](https://github.com/ugender-k/meterlatch/pull/7) verified stream drain, peer service and replacement | Same image, separate process tests for shared accounting |
| GPU replay | Frozen policy matched 549/600 answers versus 545 for fixed 7B | All 188 small calls were sentiment cases. Prices were simulated. |
| GPU latency | 80 complete pairs across two models and two modes | Paired P95 differences of 34.99–56.59 ms exceeded the 20 ms target. |
| Agent | Both Qwen models completed six authorized lookups and denied two unauthorized requests each | Functional checks only. Scripted cases also cover invalid proposals. |

Run the [developer checks](../README.md#developer-checks) first. See the [CI workflow](../.github/workflows/checks.yml) for integration commands and dependencies. Use a disposable local environment for the Compose checks. See [profiling](guides/profiling.md) for the separate GPU workflow.
