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

## Formatting diagnostics · 18 December 2026

The rerun matched both profile revisions and selection hashes. Each model repeated the first 40 shuffled GSM8K cases and all comparison and sentiment prompts. Counts below describe new outputs. The original scores remain unchanged.

| Task | 1.5B | 7B |
|---|---|---|
| GSM8K | 1 strict match, 1 alternate numeric match, 37 unparsed, 1 truncated | 34 strict matches, 4 wrong numbers, 2 truncated |
| Comparison | 71 formatting misses recovered, 29 wrong labels | 100 strict matches |
| SST-2 | 180 strict matches, 20 wrong labels | 19 strict matches, 161 formatting misses recovered, 16 wrong labels, 4 unparsed |

The smaller model recovered 71 comparisons versus 72 in the original run. Aggregate counts cannot identify which cases changed. For GSM8K, 37/40 smaller-model answers remain unresolved. The alternate match shows that strict grading can miss a correct number. It cannot explain the remaining failures. The [private capture procedure](../docs/guides/profiling.md#private-gsm8k-review) is for parser development. Freeze any revised parser before testing on separate cases.

## GSM8K parser development

On a separate 1.5B capture of the same 40 development prompts, the original strict scorer matched one answer and the provisional parser matched three. A manual reading of the captured endings before checking the references identified 38 explicit numeric answers. Thirty agreed with the reference and eight disagreed. One completion stopped at the length cap. One concluded in words without a final number. Both count as misses.

The numeric-v2 candidate recognizes concluding sentences, explicit answer markers, emphasized values and boxed quantities. It reproduced the 38 manually identified numbers, including the eight errors. Its 30/40 score is an in-sample development result. The parser was adjusted using these endings. It does not establish full-split math accuracy or change earlier measurements. Text ending in multiple quantities can still be ambiguous. Neither numeric equality nor strict matching establishes valid reasoning.

## Numeric validation on the remaining 160 prompts

On 18 December 2026 each model reran the same 160 GSM8K training prompts with the frozen numeric-v2 parser. These prompts were held out from parser development only. They appeared in the original pilot. Strict and numeric scores below use the same new responses.

| Outcome | Qwen 1.5B | Qwen 7B |
|---|---:|---:|
| Strict matches | 0 | 142 |
| Numeric matches | 97 | 144 |
| Parsed mismatches | 31 | 10 |
| Unparsed | 27 | 3 |
| Truncated | 5 | 3 |
| Numeric match rate, all 160 | 60.6% | 90.0% |
| Extraction coverage, all 160 | 80.0% | 96.3% |

Strict matches are a separate measure. The four numeric categories sum to 160 per model. Unparsed and truncated outputs count as misses. Restricting the denominator to parsed responses would hide the difference in coverage.

The 7B model recorded 47 more matches, a 29.4 percentage point advantage. If every unresolved 1.5B output received credit while all parsed judgments remained fixed, it would reach 129/160 versus 144/160. Keep 7B as the math reference. No live routing change follows from this experiment.

The [aggregate checks](figures/math-validation.json) verify the ordered selection, metadata and counts against the [pilot archive](../docs/guides/profiling.md#numeric-parser-validation). The validation files have no answer text or individual scores. They cannot establish extractor precision, paired disagreement counts or whether a routing rule can identify easier questions. Preserve the original matrix and report numeric-v2 separately.
