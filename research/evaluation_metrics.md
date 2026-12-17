# Metric definitions

- Resource savings percentage equals 100 × (baseline − router) / baseline for a positive baseline. Use the same request cohort and units.
- Quality degradation in percentage points equals 100 × (baseline quality − router quality). Report per-task outcomes and a predeclared aggregate.
- Report admitted / received, complete / received and correct / received alongside conditional correctness. Cost per correct task includes failed attempts in total cost. Mark zero denominators undefined.
- Separate predicted policy violations at dispatch from observed task error, deadline misses and group-level quality shortfalls. Report calibration bins, Brier score and expected calibration error with bin boundaries.
- Sum selected minus oracle loss using the same realized objective and constraint set. Disclose clairvoyant information and report infeasible cases and rejection penalties separately.
- Report throughput, P50/P95/P99, TTFT, TPOT, failures by attempt and logical request, successful fallbacks per fallback started, spend versus budget, duplicate effects and consumer lag. See [timing definitions](../docs/guides/observability.md).
