# Prompt-only routing pilot

**Decision: keep static routing.** Two logistic models learned to direct most sentiment requests to 1.5B. This reproduced the [task rule](adaptive.md) score without an explicit task label, but missed the proposed quality margin. The pilot estimates do not justify live routing.

| Policy | 1.5B calls | Strict matches | Normalized matches | Output tokens | Simulated units |
|---|---:|---:|---:|---:|---:|
| Fixed 7B | 0 | 155 | 224 | 19,533 | 480 |
| Task rule | 80 | 219 | 219 | 19,533 | 400 |
| Prompt predictor | 76 | 215 | 219 | 19,533 | 404 |
| Matched random | 76 | 146 | 196 | 19,750 | 404 |

All policies completed 240 requests. The predictor routed 76 of 80 sentiment prompts and no other prompts to 1.5B. It missed five more sentiment answers than fixed 7B. The paired difference was −2.083 percentage points with a descriptive stratified bootstrap interval of −4.167 to −0.417. This misses the proposed −2 point lower bound. P95 recorded latency stayed at 4,564.69 ms. The illustrative prices of one and two units per request imply a 15.83% discount. GPU demand and actual spending remain unmeasured. The matched control uses the same number of small calls and a seeded random subset.

## Fitting and calibration

Within each task sort by prompt digest. Allocate 240 rows to training, 60 to calibration, 60 to threshold selection and 240 to evaluation across tasks. The final partition matches the earlier pilot. Only the input prompt informs prediction. Bound character, word, numeric and operator counts and detect question marks, newlines, the word “only” and alternatives. These features can identify recurring prompt templates. They do not demonstrate general difficulty estimation.

Fit a regularized logistic model per deployment using expanded-v1 normalized success. Fit an intercept and positive slope on calibration logits. Apply the small model only if its calibrated estimate reaches the floor and trails the large estimate by at most two points. Pick the floor among 0.80, 0.85, 0.90 and 0.95 that routes the most small requests within a two-point empirical development loss, preferring the higher floor on ties. The chosen floor was 0.90. If no threshold qualifies, retain the large reference when allowed. Eligibility is assumed for the pilot. Runtime authentication, capacity, quotas and deployment selection are unchanged.

| Model | Raw Brier | Scaled Brier | Raw ECE | Scaled ECE |
|---|---:|---:|---:|---:|
| 1.5B | 0.08769 | 0.08699 | 0.05124 | 0.05020 |
| 7B | 0.06210 | 0.06114 | 0.03593 | 0.00204 |

Lower is better. ECE uses ten equal-width probability bins, left-inclusive with 1 in the last bin. The scaled 7B predictions put 238 of 240 observations in the top bin, so low ECE alone says little about discrimination. [Aggregate output](figures/predictive.json) includes bin counts, means and observed rates.

## Reproduction and next evidence

Run from the repository root with the original paired archive and exact private manifest. Use a fresh output filename.

```sh
mkdir -p .cache
PYTHONPATH=src:. uv run --locked python -m benchmarks.predictive scripts/results.zip vm-benchmark/cases.jsonl --freeze .cache/pilot-policy.json
```

For a separate compatible 600-case archive, replace both input paths and use `--frozen .cache/pilot-policy.json`. This prevents refitting, checks model metadata and rejects exact prompt reuse. Review near duplicates and template overlap separately. Keep the coefficients and exclusion hashes private.

The pilot was already inspected and the original math scorer penalizes noncanonical answers. The aggregate numeric reruns cannot relabel individual prompts. Before a confirmatory study, collect paired per-case scores with a frozen evaluator, group related prompts, and freeze the workload, error margin and resource metric before scoring. Evaluate safety and authorization separately before any live use.
