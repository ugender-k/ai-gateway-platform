# Reviewing the independent GPU run

**Status — awaiting the two-model VM archive.** The previous pilot remains
the only model-selection evidence. This procedure runs offline on the
analysis host. It does not start a model or contact the VM.

Keep the private evaluation kit on the analysis host. Its original
`cases.jsonl` and `policy.json` must remain unchanged. Save the returned
`gpu-results.zip` under `scripts/`. The two exchange archives are ignored
by Git. Run from the repository root.

```bash
mkdir -p benchmarks/raw_results
PYTHONPATH=src:. uv run --locked python -m benchmarks.review_gpu \
  scripts/gpu-results.zip --kit .cache/final-eval/gpu-eval \
  > benchmarks/raw_results/gpu-review.json
```

If the private kit lives elsewhere, pass the extracted directory containing
both files. The public repository deliberately omits private inputs.
A nonzero exit invalidates the report. Keep the original archive and
resolve the mismatch before publishing figures.

## Review before publication

1. Verify both model identities, the pinned revisions, serving configuration,
   and workload and policy hashes. The importer checks all seven archive
   members without extracting files and replays both scores on 600 paired
   observations. Keep the returned archive digest with the run record.
2. Use expanded-v1 as the primary comparison with fixed 7B and the matched
   random mixture. Report the paired interval and the two-percentage-point
   margin. Present numeric-v2 separately as a GSM8K sensitivity check.
   Do not tune the frozen threshold on this sample.
3. Report the six authorized lookups and two denials per model separately.
   Count gateway errors and invalid proposals as failures. Eight cases
   provide a functional check only.
4. Review all 20 pairs per model and mode. Report failures first. The paired
   elapsed-time P95 uses only complete pairs. First content and inter-event
   gaps describe streaming chunks. Buffered tokens/s is serial throughput.
   Never infer GPU cost savings from request counts.
5. Append the reviewed measurements and caveats to the
   [evidence register](../../research/results.md). Update the
   [report](../../research/technical_report.md), [verification](../verification.md)
   and README only after checking consistency. Keep the runtime route static
   pending a separate deployment decision.

The archive contains labels and timing observations. Without original model
outputs the importer cannot independently regrade answers, authenticate the
VM or establish that a run occurred. Synthetic validation checks the file
contract only.
