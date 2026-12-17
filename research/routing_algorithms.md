# Policy ladder

1. Fixed strongest and cheapest models selected on development data. Uniform random and round robin establish naive controls.
2. Fit a random two-model mixture to the target development cost. For cheap and strong mean costs c and s with s > c, use strong probability (target − c)/(s − c) when in range. Flag unmatched costs. Report realized held-out cost and a mixture frontier, with the same eligibility and coverage rules.
3. Compare task-only and length-only rules with a linear scan for the cheapest feasible deployment. Break ties by predicted latency and stable ID. No solver or remote prediction call is required.
4. Train per-model logistic correctness predictors. Compare embedding kNN and boosted trees only after calibration. Predict incremental benefit, including cases where both answers fail. Evaluate cost, latency, quality, reliability and balanced score variants within the feasible set.
5. Compare an offline outcome oracle and an offline budget optimizer with online greedy upgrades using positive quality gain per positive incremental cost. Handle dominance and zero-cost improvements separately.
6. Later simulate epsilon-greedy, UCB, LinUCB and Thompson sampling on eligible actions. Define reward as task quality minus weighted normalized resource, latency and failure penalties. Freeze weights and avoid counting failure twice. Log propensities, delayed labels and observation bias. Do not experiment on live tenants without separate approval.
