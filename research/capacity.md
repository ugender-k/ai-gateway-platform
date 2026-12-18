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
