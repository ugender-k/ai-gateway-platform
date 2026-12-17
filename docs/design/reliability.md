# Execution policy

Use one monotonic absolute deadline including pool wait, admission, retries and response transfer. Bound pending work and active attempts per deployment. Reject saturation early. Drain on shutdown with a finite grace period.

| Condition | Action |
|---|---|
| Invalid input or authorization | Reject before dispatch |
| Confirmed connection failure before sending | Retry within limits |
| Rate limit or transient upstream error | Respect retry guidance, policy, spend and deadline |
| Timeout after send | Record uncertain execution, default to no automatic retry |
| Committed response fails | Close stream, record incomplete, never emit success |
| Mandatory quota or ledger unavailable | Fail closed |
| Optional analytics offline | Bounded queue and drop counter, durable events follow outbox policy |

The gateway uses capped exponential backoff with full jitter, per-request attempt limits and a deployment-wide retry budget. Open a breaker on sustained transient failures with minimum evidence. After cooldown allow limited half-open probes. Close on recovery or reopen on failure. Tune thresholds in fault tests. Disable hidden transport retries and control SDK retries during measurement.

## Local retry policy · 17 December

All limits apply to one configured deployment in one worker. These starting values are engineering choices, not benchmark results. Multiple workers multiply local capacity.

| Variable | Default | Behavior |
|---|---|---|
| MAX_ACTIVE | 64 | Hold a slot from admission through backoff and final send |
| MAX_PENDING | 64 | Additional waiting chats, zero for immediate rejection |
| MAX_ATTEMPTS | Native 1, Compose 2 | 1–4 attempts, only ConnectError and ConnectTimeout can retry before commitment |
| RETRY_BUDGET | 8 | Rolling 60-second retry allowance per worker |
| BREAKER_THRESHOLD | 5 | Count failed attempts, reset on success |
| BREAKER_COOLDOWN | 10 seconds | Allow a single probe after cooldown |
| DRAIN_SECONDS | 5 | Grace before cancelling remaining tasks during application drain |

The cap applies after input parsing. It does not limit TCP connections or simultaneous uploads. Use 503 overloaded for exhausted slots and 503 circuit_open when no probe is permitted. HTTP 429 is passed back without automatic replay. Retry delays are uniform between zero and min(500 ms, 50 ms × 2^(attempt − 1)). The total request deadline includes all waits. An expired request can spend up to 100 ms attempting a final error response or empty closing frame.

HTTP transport errors, upstream 5xx, invalid responses and deadline expiry during inference count toward breaker failure. An abandoned client, stalled write or throttle is neutral. A cancelled probe releases its position. Older completions cannot close a newer circuit generation. Attempt success is nullable for neutral or interrupted execution. Provider billing cannot be inferred from a disconnect.

Uvicorn stops accepting new connections before lifespan teardown. Compose gives Uvicorn 10 seconds for server-level graceful shutdown. Application drain then rejects new admissions, makes readiness fail and cancels remaining work after DRAIN_SECONDS. Cancellation assumes cooperative async code. A blocked process still requires the container stop limit.
