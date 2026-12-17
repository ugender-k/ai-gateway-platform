# Verification for v0.1.0

The default deployment uses local mock inference. The optional accounting and monitoring stacks require separate startup. The observations below come from local development runs. Hosted CI and production load are still unverified.

| Check | Evidence | Limits |
|---|---|---|
| Automated suite | 114 passing tests | Includes a simulated streaming server for VM tooling |
| Streaming | With 500 ms artificial spacing, three SDK events arrived at 9.50, 508.96 and 1010.70 ms. Saturation returned 503 with zero attempts. A new call succeeded after disconnect. | One local TCP sample. Remote cancellation remains unverified. |
| Shared accounting | Two replicas, 20 duplicate requests, one dispatch, one generated token charged, zero outstanding holds or leases | Local integration run |
| Event delivery | Applied, duplicate and quarantined outcomes. Four generated tokens after replay and one DLQ acknowledgement. | Single-broker setup |
| Monitoring | Local incident smoke reported complete | No independent performance measurements |
| Routing | [Paired evidence and simulated replay](../research/results.md) | No demonstrated GPU savings or quality guarantee |

Run the [developer checks](../README.md#developer-checks) first. See the [CI workflow](../.github/workflows/checks.yml) for integration commands and dependencies. Use a disposable local environment for the Compose checks. See [profiling](guides/profiling.md) for the separate GPU workflow.
