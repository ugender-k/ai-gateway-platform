# Evaluation protocol

Before final runs freeze the primary workload mix, fixed reference, margin, resource unit, confidence method, exclusion rules, minimum coverage and policy versions. Use pilot disagreement and clustering to power the main study. The initial 3000–6000 request range is provisional.

1. Generate paired model outcomes sequentially, alternating model order across repeated blocks where feasible. Record failures and missing outcomes explicitly.
2. Separate decision-time features from outcome columns. Fit predictors on training data, calibrate and select thresholds on independent development data. Keep held-out outcomes inaccessible until decisions are frozen.
3. Replay all policies on identical requests and compare cost, correctness, rejection and latency evidence. Preserve model revision and decoding settings. Report missing-pair sensitivity.
4. For quality difference router minus strong, require a one-sided 97.5% lower bound above −0.02 for non-inferiority. Report paired stratified bootstrap intervals for resource savings and quality, clustering related prompts. Predeclare the primary comparison and adjust secondary confirmatory tests.
5. Compare with random mixtures at comparable realized resource use. Report both the hypothesis of 20–30% GPU demand reduction and the observed interval. Keep commercial pricing simulations separate.
6. Test load, outages and recovery using the [gateway protocol](../docs/guides/benchmarking.md). Use independent repetitions and temporal blocks for uncertainty. Distinguish mock, simulation and actual GPU measurements.
