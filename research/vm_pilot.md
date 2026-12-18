# When does a smaller model help?

**18 December 2026 · Expanded VM pilot**
Routing the 200 sentiment prompts to Qwen2.5 1.5B AWQ and leaving the other 400 on 7B AWQ matched the 7B normalized score. It moved just 400 of 49,363 baseline output tokens. Both models generated two tokens per sentiment request on average. Total output tokens stayed unchanged.

![Paired normalized scores and output throughput](figures/pilot.svg)

## Answer quality

| Task | Cases | 1.5B strict | 1.5B normalized | 7B strict | 7B normalized |
|---|---:|---:|---:|---:|---:|
| Addition | 100 | 88 | 88 | 97 | 97 |
| Comparison | 100 | 0 | 72 | 100 | 100 |
| GSM8K | 200 | 1 | 1 | 176 | 176 |
| SST-2 | 200 | 180 | 180 | 19 | 180 |
| Total | 600 | 269 | 341 | 392 | 553 |

The scorer trims whitespace. Normalization allows case differences and one terminal punctuation mark for class labels. GSM8K requires a final numeric line prefixed with `####`. Six small and five large math responses hit the cap. The archive retains scoring flags without answer text, so the remaining errors cannot be attributed to reasoning or formatting alone.

The models both passed 329 cases after normalization. Only 1.5B passed 12, only 7B passed 224 and neither passed 35. A selector with perfect hindsight could pass 565/600. On SST-2, each model passed ten prompts the other missed.

The task rule scored 553/600 under both grading conventions. Its strict gain of 161 matches reflects label formatting. The rule uses known task labels and was chosen after seeing this pilot. The same normalized total does not establish equivalent quality on unseen traffic. Validate on independent examples with a real classifier and compare against a matched-cost random allocation before changing routing.

## Streaming load

| Model | Workers | Output tok/s | P95 first content (ms) | P95 completion (ms) | Mean GPU utilization |
|---|---:|---:|---:|---:|---:|
| 1.5B | 1 | 66.39 | 36.01 | 7744 | 19.0% |
| 1.5B | 2 | 130.02 | 53.51 | 7905 | 19.3% |
| 1.5B | 4 | 258.60 | 59.75 | 7959 | 19.4% |
| 7B | 1 | 67.50 | 38.66 | 7649 | 50.2% |
| 7B | 2 | 132.19 | 55.46 | 7795 | 50.1% |
| 7B | 4 | 263.61 | 63.84 | 7784 | 50.3% |

All 1,272 measured requests completed without transport errors. All 72 load requests hit 512 tokens. Each window has 12 requests, so nearest-rank P95 is the maximum. Each configuration ran once on a 16 GiB device. Peak sampled device memory was 13,487 MiB for 1.5B and 13,353 MiB for 7B. Utilization and memory include other device activity. Neither measures marginal cost. The two models ran separately via loopback, outside the gateway. Throughput differences are descriptive and have no repeated-trial uncertainty estimate.

## Reproduction

Both runs used vLLM 0.31.0, AWQ, FP16, eager execution, 4,096 context, four sequences, memory fraction 0.80, temperature zero and seed 1729. The [profiling guide](../docs/guides/profiling.md) describes training-split sampling, synthetic prompts and the paired run. The [aggregate data](figures/pilot.json) records model revisions, archive and manifest hashes. Raw records remain private.

```sh
uv run --locked python -m benchmarks.analyze scripts/results.zip --out benchmarks/raw_results/recomputed
```

The analyzer reads request rows and device samples directly and uses recorded wall-clock windows. It ignores the supplied comparison summary. Compare the generated JSON and SVG with the published files for the same archive. New runs will have different timings and archive hashes.
