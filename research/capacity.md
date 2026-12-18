# How far did batching scale?

On an NVIDIA L40-16Q, throughput kept rising through 16 workers. For 512-token outputs, the final doubling from 8 to 16 workers raised median aggregate throughput by 98% for both models. **The sweep ended before a throughput plateau appeared.** The 16-worker window is one burst, so this is a measured operating point rather than a sustainable capacity estimate.

![Throughput and first-content latency by client concurrency](figures/capacity.svg)

## Median output tokens per second

| Workers | 1.5B · 128 | 7B · 128 | 1.5B · 512 | 7B · 512 |
|---:|---:|---:|---:|---:|
| 1 | 65.47 | 66.68 | 64.93 | 66.66 |
| 2 | 126.33 | 129.92 | 127.28 | 130.88 |
| 4 | 250.99 | 255.82 | 253.75 | 259.81 |
| 8 | 494.41 | 506.95 | 502.08 | 517.30 |
| 16 | 963.62 | 985.84 | 992.61 | 1,025.48 |

At 16 workers and 512 tokens, the three 1.5B trials ranged from 989.65 to 993.75 tokens/s. The 7B trials ranged from 1,009.68 to 1,025.68 tokens/s. The larger model led by 3.3% at the median. Three windows per condition in one process do not establish a general speed advantage.

| 16 workers, 512 tokens | 1.5B | 7B |
|---|---:|---:|
| Throughput relative to one worker | 15.29× | 15.38× |
| P95 first content | 92.63 ms | 95.45 ms |
| P50 approximate time per output token | 15.97 ms | 15.43 ms |
| P95 full response | 8.24 s | 7.98 s |
| Mean device utilization | 19.9% | 51.7% |
| Peak KV cache usage | 2.0% | 6.5% |

Each cell summarizes three window statistics by their median. With 16 requests, nearest-rank P95 equals the slowest response in each window. The first-content delay roughly doubled versus one worker while per-token time changed little. The throughput gain comes primarily from serving more requests together.

## Queue and resource evidence

Across 60 windows the observed client overlap and peak running count reached every requested concurrency. No sampled waiting requests or counter increments for preemption were recorded. The highest window mean queue time was 0.107 ms. Short waits can fall between samples. Peak device memory reached 13,507 MiB and 13,401 MiB for 1.5B and 7B respectively. Lower sampled utilization for 1.5B does not establish savings in GPU time, energy or rental cost. Keep 7B as the reference and test queueing above the configured slot count before assigning capacity weights.

## Provenance and reproduction

Measured 18 December 2026, small model first, then large, on the same reported L40-16Q profile with 16,384 MiB and driver 535.183.06. Both ran vLLM v0.31.0 in eager mode with AWQ, FP16, 4,096 context, 16 sequences and a 0.80 memory fraction. Linux client, Python 3.10.12, seed 1729, temperature zero and forced output lengths. Of 960 requests, all reached their target, totaling 307,200 output tokens. There were 3,440 monitoring samples. This measures direct loopback inference without gateway or network overhead beyond loopback.

[Aggregate measurements](figures/capacity.json) include the archive checksum, revisions and all trial rates. The analyzer reconstructs the ordered workload hashes, timings and counter summaries and checks them against the archived summary. It rejects incomplete or off-target sweeps. The archive remains private. See the [VM protocol](../docs/guides/profiling.md#direct-inference-capacity).

```sh
uv run --locked python -m benchmarks.capacity scripts/capacity-results.zip --out benchmarks/raw_results/capacity
```

## Scheduler controls at 32 clients

On 18 December 2026 we compared 16 and 32 scheduler slots using the same model revisions, L40-16Q profile and ordered prompt hashes. Each model ran three 96-request windows at 8, 16 and 32 clients per configuration. All 3,456 measured requests reached 512 output tokens, totaling 1,769,472 tokens with no reported preemptions. The following cells are medians across the three windows at 32 clients.

| Model | Slots | Output tok/s | P95 first content | Mean queue time | Peak running / waiting |
|---|---:|---:|---:|---:|---:|
| 1.5B | 16 | 914.48 | 9,125.74 ms | 7,410.27 ms | 16 / 16 |
| 1.5B | 32 | 1,950.34 | 120.76 ms | 0.072 ms | 32 / 0 |
| 7B | 16 | 935.63 | 9,132.50 ms | 7,243.46 ms | 16 / 16 |
| 7B | 32 | 1,924.50 | 149.23 ms | 0.061 ms | 32 / 0 |

With 16 slots, going from 16 to 32 clients changed throughput by +1.4% for 1.5B and less than 0.1% for 7B. Raising the slot limit at 32 clients improved throughput by 2.13× and 2.06× respectively. The queue disappeared from samples in every 32-slot trial. This identifies the 16-slot scheduler ceiling for this workload. The hardware ceiling remains unknown. Variation at 8 and 16 clients also suggests background or run-order effects. The models ran sequentially and these closed-loop workloads do not establish a production SLA.

At 32 slots and 32 clients, 1.5B delivered 1,912.58–1,955.82 tok/s and 7B delivered 1,904.85–1,943.62 tok/s. Those ranges overlap. Neither this result nor sampled GPU utilization supports claiming a smaller model saves money.

### Offline admission experiment

For each combination of model and slot count, discard load points where any of the three trial P95s exceeds an illustrative time-to-first-content target. Among the remainder choose the highest minimum observed throughput, breaking ties toward fewer workers. Return no candidate when nothing qualifies. These targets are exploratory and chosen after inspecting this workload.

| Model | Slots | 100 ms | 150 ms | 200 ms |
|---|---:|---:|---:|---:|
| 1.5B | 16 | None | 16 | 16 |
| 7B | 16 | None | 16 | 16 |
| 1.5B | 32 | 16 | 32 | 32 |
| 7B | 32 | 8 | 16 | 32 |

The entries are tested worker counts. For 7B at 32 slots and 32 workers the median trial P95 was 149.23 ms, but one trial reached 159.05 ms. A 150 ms screen therefore selects 16 workers. These observations constrain only the fixed synthetic load. They do not estimate per-request GPU cost or authorize a new live policy.

Reproduce the [paired results](figures/queue-comparison.json) with both original archives. The analyzer checks profiles, schedule, token counts, telemetry summaries and records source hashes before screening. It does not use the private diagnostic responses.

```sh
uv run --locked python -m benchmarks.queue_replay scripts/queue16-results.zip scripts/queue32-results.zip
```
