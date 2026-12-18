# Results register

The first routing experiments are synthetic controls. VM inference summaries are recorded below. The [expanded VM pilot](vm_pilot.md) records device utilization and throughput. Per-request GPU demand remains unmeasured. The target thresholds in the [protocol](experimental_design.md) and [gateway benchmarks](../docs/guides/benchmarking.md) are hypotheses.

Each future entry must identify run ID, evidence type, date, revision, workload and model hashes, hardware, policy, raw artifact location, sample counts, exclusions, confidence intervals, conclusion and limitations. Record negative results and interrupted runs. Never substitute simulated prices for actual expenses.

SDK and protocol checks verify functionality. The separate benchmark runs below provide performance observations.

## 17 December 2026 · routing-baseline-002

**Finding.** On these synthetic cases the empirical scan added no value over the task rule. Both chose exactly the same deployment for all 40 held-out cases. Both missed two additional answers compared with fixed large, a five percentage point gap. This exceeds the proposed two-point margin on point estimates alone. No non-inferiority or real GPU savings claim is supported.

All entries below are simulated, including the demand column. All policies admitted and completed all 40 arrivals. Lower demand is better.

| Policy | Correct | Success | Mean simulated demand (ms) |
|---|---:|---:|---:|
| Fixed compact | 32 | 80% | 1.988 |
| Fixed large | 39 | 97.5% | 3.992 |
| Round robin | 35 | 87.5% | 2.985 |
| Uniform random | 33 | 82.5% | 2.944 |
| Length rule | 36 | 90% | 3.038 |
| Task rule | 37 | 92.5% | 2.488 |
| Empirical scan | 37 | 92.5% | 2.488 |
| Development-cost-matched random | 32 | 80% | 2.526 |

The matched random policy used a frozen 25.477% probability of choosing large. Development means were 1.989 and 3.995 against a 2.500 target. On held-out cases its realized cost exceeded the scan by 1.53%. A single seed and 40 arrivals cannot establish superiority. The deliberately shifted cost distribution made the compact deployment cheaper on complex cases after profiling, so the historical ranking was stale even though the freshness check passed.

**Measured locally.** Python 3.12.12 on macOS arm64, 1,000 warm-up selections and 10,000 timed selections over two preconstructed candidates. P50 1.000 µs, P95 1.125 µs, P99 1.291 µs. This measures the pure selector only. It omits feature acquisition, profile lookup, tokenization, telemetry, admission, storage and inference. A prior harness run routing-baseline-001 measured 0.959 µs P95. It is retained separately. No confidence intervals were calculated for this pilot.

**Reproduction.** Run `uv run --locked python -m benchmarks.replay --out benchmarks/raw_results/my-run` from the root. Seed 1729, policy sim-v1. The paired fixture contains 200 generated feature records with two simulated outcomes each. The profile, development and test sets contain 120, 40 and 40 records respectively. The profile data is divided into simple and complex strata. The choice file is written before scoring. The separate public pilot prompt file is not the source of these simulated outcomes.

The private routing-baseline-002 archive includes matrix.json, profiles.json, decisions.json, by_task.json, timing.csv and summary.json with five verified SHA-256 hashes, environment, policy, per-policy totals and 11 random-mixture points. No Git revision was available. No model weights, live GPU, paid service, benchmark corpus or private data were used.

## 17 December 2026 · VM synthetic pilot, summary evidence

Private pilot summaries for the two models report live Qwen2.5 Instruct AWQ inference. Both match the regenerated manifest SHA-256 71a2de3641d73376fd0faed2221760bda92c431639cc1f9cc8c1cd068caf714d. There are 100 addition and 100 comparison prompts (63 yes and 37 no). Both had 200 valid responses and 200 usage reports. These are sequential HTTP completion measurements on synthetic tasks.

| Model | Strict correct | Addition | Comparison | P50 ms | P95 ms | Output tokens |
|---|---:|---:|---:|---:|---:|---:|
| 1.5B | 88/200 | 88/100 | 0/100 | 61.890 | 94.175 | 654 |
| 7B | 197/200 | 97/100 | 100/100 | 66.356 | 93.846 | 653 |

7B is the reference for this pilot. A rule using 1.5B only for addition and 7B for comparison would score 188/200 on these same cases, 4.5 percentage points below 7B. This misses the provisional 2-point margin. The 1.5B comparison result needs investigation because whitespace-stripped exact match rejects capitalization and punctuation. Even recovering all 100 comparisons would leave 1.5B at 94% with addition scores unchanged. No production routing change is warranted.

Summary-only evidence cannot establish paired error overlap, explain the zero, reproduce per-case percentiles or estimate GPU savings. No confidence intervals or production generalization claims. Model revisions and serving details need the per-case records. See docs/guides/profiling.md for the separate diagnostic.

## 17 December 2026 · Paired VM evidence and diagnostic follow-up

The raw pilot files were reviewed locally and are excluded from the repository. cases.jsonl matched the seeded generator. small.jsonl and large.jsonl each had all 200 distinct case IDs in order, identical per-case prompt hashes across models, HTTP 200, valid usage totals and stop finishes. Recomputed exact-match flag totals and nearest-rank latency percentiles agree with both summaries. Original answer text was not retained, so individual correctness flags cannot be independently rescored.

Both runs used vllm/vllm-openai:v0.31.0, AWQ, FP16, 4096 context, four sequences, 0.80 memory fraction and eager execution. Revisions were 3ecffa0ceb27851800f45519bab9c457a04405e1 (1.5B) and b25037543e9394b818fdfca67ab2a00ecc7dd641 (7B).

| Strict outcome | Addition | Comparison | Total |
|---|---:|---:|---:|
| Both correct | 86 | 0 | 86 |
| Only 7B correct | 11 | 100 | 111 |
| Only 1.5B correct | 2 | 0 | 2 |
| Neither correct | 1 | 0 | 1 |

The smaller model alone passed addition-099 and addition-111. Both missed addition-139. An oracle selecting after observing both answers could reach 199/200, just two additional successes over fixed 7B. This is an upper bound on this pilot only.

comparison-check.json matched the small model revision, manifest, 100 comparison IDs and labels. The rerun yielded zero strict matches, 71 format-only misses and 29 wrong labels. After limited normalization, all 37 no cases and only 34 of 63 yes cases were correct. Every wrong label was no. These are rerun observations, not a retrospective correction. Combining rerun comparisons with original addition would yield 159/200 under mixed scoring. Keep original strict results intact.

Mean client latency was 67.537 ms for 1.5B versus 67.385 ms for 7B. On addition alone the means were 86.484 and 85.997 ms. No demonstrated mean latency benefit from sending addition to 1.5B. Keep 7B as reference. GPU demand remains unknown.

## Direct inference capacity

See the [16-slot capacity sweep](capacity.md) for the paired fixed-length throughput, latency and queue measurements.

## Adaptive routing replay

[Eight policies on the paired VM pilot](adaptive.md) compare normalized outcomes, measured output tokens and simulated prices. Neither candidate cleared the proposed quality criterion.

## Prompt-only predictor

[Calibrated logistic replay](predictive.md) tied the task rule on the pilot. The quality margin remains unmet.

## Loopback burst and lifecycle diagnostics · 18 December 2026

Measured on macOS arm64, Darwin 27.2.0, Python 3.12.12. See the
[burst protocol](../docs/guides/benchmarking.md) for reproduction. The raw
records under ignored `benchmarks/raw_results/` include workload hashes,
start times, revisions, outcomes and per-request elapsed milliseconds.
No model weights were loaded. The test used one synthetic public ping,
single-key auth, one local mock and default static dispatch.

### burst-001.jsonl · 1760025

Five passes, 150 batches, 38,320 measured requests across all arms.
26,152 succeeded, 11,471 returned HTTP 503 and 697 failed at transport
(693 connect, four read). The server logs recorded 11,471 overload outcomes.
All measured batches are included. Warm-up requests are excluded.

| Arm and offered batch | HTTP 200 | HTTP 503 | Transport failures | Median successful P95 ms [bootstrap endpoints] |
|---|---:|---:|---:|---:|
| Direct 10 | 50 | 0 | 0 | 308 [257, 329] |
| Gateway 10 | 50 | 0 | 0 | 304 [269, 323] |
| Input screening 10 | 50 | 0 | 0 | 307 [269, 313] |
| Exact cache 10 | 50 | 0 | 0 | 44 [16, 314] |
| Direct 1,000 | 5,000 | 0 | 0 | 904 [873, 930] |
| Gateway 1,000 | 640 | 4,360 | 0 | 1,053 [1,034, 1,099] |
| Direct stream 1,000 | 4,705 | 0 | 295 | 963 [825, 982] |
| Gateway stream 1,000 | 640 | 4,045 | 315 | 1,084 [1,065, 1,116] |

The default 64 active and 64 waiting slots bounded simultaneous work.
Requests could also arrive after earlier calls completed. At 1,000 offered
requests, each default gateway batch completed 128. The cache was eligible
only for repeated public ping and has a 60-second TTL. No hit rate was
measured. The generator, gateway and upstream shared a host. Other local
test processes overlapped some passes. Connection failures on both paths,
non-monotonic timings and broad intervals preclude attributing the latency
difference to gateway processing. This diagnostic cannot verify sustained
capacity, the 20 ms processing target or production cache savings.

### lifecycle-001 through lifecycle-003 · 0633c51

Three [process replacement trials](../docs/guides/replica-lifecycle.md)
completed the original stream after SIGTERM. Time to exit was 879, 871 and
876 ms with two injected 400 ms inter-frame delays. In all three trials a
replacement enforced the budget after idle peer loss. Midstream SIGKILL
preserved the unconfirmed eight-token hold and the remaining one-token
allowance. Provider death returned 503 while gateway readiness stayed 200.
The initial harness retained a parent listener, causing a timeout after
provider death. Closing that duplicate descriptor corrected the harness
before the three recorded trials. These are functional checks on disposable
SQLite and Redis. No production failover interval was estimated.

### queue-001.jsonl · 0633c51

A separate comparison repeated five buffered 1,000-request bursts per arm.
Both arms used 64 active slots. All 10,000 measured requests are included.

| Waiting slots | HTTP 200 | HTTP 503 | Transport failures | Median successful P95 ms [bootstrap endpoints] |
|---:|---:|---:|---:|---:|
| 64 | 1,151 | 3,849 | 0 | 1,084 [895, 5,139] |
| 936 | 4,999 | 0 | 1 read | 4,969 [4,782, 8,278] |

The larger queue admitted more work and increased waiting time. The client
saw one read failure, so this run does not establish lossless service.
The baseline completion count varied between runs because a burst of client
tasks does not guarantee simultaneous arrival. Successful latency excludes
rejected calls, which also changes the population. Keep defaults unchanged
until a sustained arrival test measures deadline attainment and memory.

## Sustained paired loopback · 18 December 2026 · d72f470

The [fixed-rate protocol](../docs/guides/benchmarking.md) ran on macOS
arm64, Python 3.12.12 with a 250 ms mock delay. Each fresh process set
served 40 arrivals/s per path for 60 seconds of warm-up and 300 seconds
of measurement. All 24,000 warm-up calls and 120,000 measured calls
returned valid responses. There were no dropped schedules or excluded pairs.
Peak generator concurrency was 24 tasks. The highest trial P95 dispatch lag
was 2.854 ms.

| Trial | Direct P95 ms | Gateway P95 ms | Paired difference P95 ms |
|---|---:|---:|---:|
| 1 | 253.951 | 256.720 | 3.600 |
| 2 | 254.401 | 257.018 | 3.618 |
| 3 | 254.093 | 256.671 | 3.489 |
| 4 | 254.452 | 256.902 | 3.556 |
| 5 | 254.018 | 256.526 | 3.350 |

The median trial P95 of the 60,000 paired client latency differences
was 3.556 ms (observed trial range 3.350–3.618 ms). Each trial stayed
below the proposed 20 ms threshold for this workload. The difference is
computed within each pair before taking percentiles. Processes shared one
host. Single-key mock dispatch excludes shared accounting, GPU inference,
and production network conditions. This experiment provides no saturation
estimate or isolated internal processing measurement.

Local evidence file `benchmarks/raw_results/sustained-001.jsonl` has SHA-256
`3e16e042c6a27872eba4fabb8229daec0853c4890645252f90462bccae40290e`.
