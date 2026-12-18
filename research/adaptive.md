# Can task-aware routing preserve quality?

**Exploratory replay · 18 December 2026.** Keep the fixed 7B reference. The constrained policy saved 80 simulated price units but lost five normalized matches on 240 requests. The observed gap of −2.083 percentage points exceeds the proposed two-point margin. It also left generated token volume unchanged. No GPU savings are established.

## Paired policy comparison

The same 240 requests were admitted and completed by every policy. P95 is the nearest-rank latency from the chosen direct VM observations. One simulated request costs one unit on 1.5B or two units on 7B. These prices illustrate a trade-off and have no monetary or GPU interpretation.

| Policy | Small requests | Normalized matches | Delta vs 7B (pp) | Simulated units | Output tokens | P95 (ms) |
|---|---:|---:|---:|---:|---:|---:|
| Fixed 7B | 0 | 224 | 0 | 480 | 19,533 | 4,565 |
| Fixed 1.5B | 240 | 138 | −35.83 | 240 | 21,025 | 5,320 |
| Uniform random | 120 | 183 | −17.08 | 360 | 20,395 | 5,075 |
| Task rule | 80 | 219 | −2.08 | 400 | 19,533 | 4,565 |
| Length rule | 40 | 222 | −0.83 | 440 | 19,533 | 4,565 |
| Constrained | 80 | 219 | −2.08 | 400 | 19,533 | 4,565 |
| Matched random | 80 | 195 | −12.08 | 400 | 20,332 | 5,075 |
| Hindsight oracle | 154 | 224 | 0 | 326 | 19,957 | 4,982 |

The constrained policy chose exactly the task rule, sending sentiment to 1.5B. Its 24-match advantage over the seeded matched control is descriptive. A uniform random selection of 80 small requests has an expected 195.33 matches given these outcomes. The length rule's point estimate falls within the margin, but its descriptive paired 95% interval spans −2.083 to 0 points. The constrained interval spans −4.167 to −0.417. Neither clears the proposed lower-bound criterion.

## Method and limits

- Verify the frozen case manifest against the private paired archive. Within each task sort by prompt SHA-256, fit on the first 60% and evaluate on the remaining 40%. Exact duplicate prompt hashes are rejected. The complete pilot has been inspected previously, templates recur across partitions and the task rule was motivated by full-pilot observations. This is not a fresh test.
- Retain the original expanded-v1 scoring flags. Later GSM8K reruns have aggregate counts only. The original strict numeric format particularly penalizes 1.5B. The oracle prefers the cheaper model on quality ties and uses actual answers. It cannot be deployed.
- Fit the largest character threshold whose observed profile loss is at most two points, including all ties. The resulting cutoff was 47 characters. Task-based policies assume known request classes. The constrained screen requires at least 59 examples per task and model, Wilson lower endpoints of 0.75 quality and 0.90 valid responses, maximum observed latency at most 10 seconds and at most two simulated units per request. It selects the cheapest passing deployment or rejects explicitly. Fixed and random baselines assume both deployments available. Random controls use seed 1729 and fixed quotas.
- Intervals resample paired differences within each task 5,000 times with the policy fixed. They omit model refitting, related-prompt clustering and deployment variability. The separate [capacity study](capacity.md) used synthetic concurrent requests. It cannot provide per-request GPU demand for this serial workload.
- Before changing live selection, freeze the scorer, replace known classes with deployable inputs, validate on a fresh workload and measure resource use against a matched control. Keep authorization and admission in the gateway.

## Reproduce privately

Use the original expanded benchmark archive and its exact shuffled manifest, not the earlier 200-case synthetic file. The command writes aggregate JSON to standard output. See [saved results](figures/adaptive.json).

```sh
PYTHONPATH=src:. uv run --locked python -m benchmarks.adaptive scripts/results.zip vm-benchmark/cases.jsonl
```
