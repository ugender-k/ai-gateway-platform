# Decision model

Let $d$ identify a versioned model deployment and $u=(\phi(x),z_t)$ contain only pre-dispatch features and observable state. For each candidate estimate expected GPU demand $\hat G_d$, task quality $\hat Q_d$, conditional latency quantile $L_{d,.95}$ and probability $R_d$ of valid completion within the deadline. Quality on valid responses and task success over all arrivals are separate estimands.

## Selection

Let $H_d$ require authorization, capability, privacy, model-specific input plus capped output fitting context, fresh health and free capacity. Use lower bounds for quality and reliability, an upper bound for the latency quantile and a conservative spending hold $b_d$ in the same units as remaining budget $B$.

$$
\mathcal F = \{d:H_d=1,\ b_d\le B,\ \underline Q_d\ge Q_{\min},\
\underline R_d\ge R_{\min},\ \overline L_{d,.95}\le L_{\max}\}
$$

$$
d^*=\arg\min_{d\in\mathcal F}\hat G_d
$$

Reject empty sets explicitly. Check the hold atomically. A prediction is never a hard spending cap. If no safe billable bound exists, exclude that deployment from hard-budget policies. Statistical bounds describe comparable populations under assumed stability. They cannot guarantee a specific answer.

## Estimation

Train or tabulate output length, correctness and service demand offline by task, length, model and configuration. Include live queue, capacity, error counts and age at decision time. Begin with empirical quantiles and binomial lower bounds in adequately populated strata. Evaluate sparse groups, drift and simultaneous selection bias on independent calibration data. Enforce maximum snapshot age. Profile latency end to end rather than adding component percentiles.

Approximate demand initially by $a_d+b'_dT_{in}(d,x)+c_d\hat T_{out}(d,x)$ within a fixed batching regime. Validate against held-out occupied GPU time windows. Do not sum overlapping per-request wall times. Amortized cost divides all window expenses including idle time and failures by successful output tokens, when positive. Marginal expense is the change in actual provisioned cost. Simulated API cost uses disjoint uncached, cache-read, cache-write and billable output tokens at versioned per-million rates plus other fees.

For an execution plan $\pi$, $\mathbb E[C_\pi]=\sum_k P(I_k=1)\mathbb E[C_k\mid I_k=1]$ where $I_k$ marks an attempted call. Include failed work. Reserve for permitted attempts or require a fresh hold before each. Correlated failures make independent retry assumptions unsafe.

## Extensions

After eligibility, minimize $J=\alpha\tilde C+\beta\tilde L+\gamma(1-\hat Q)+\delta(1-\hat R)$ with nonnegative weights summing to one. Freeze nondegenerate normalization ranges on development data and disclose out-of-range values. Report nondominated points too, since weighted sums can miss nonconvex regions.

For a fixed workload window maximize $\sum_{ij}y_{ij}\hat Q_{ij}-\lambda\sum_i(1-a_i)$ with binary admission $a_i$, binary assignment $y_{ij}$, $\sum_j y_{ij}=a_i$, eligibility $y_{ij}\le H^{feasible}_{ij}$, total holds bounded by window budget and $\sum_i y_{ij}G_{ij}\le K_j$ in GPU-seconds. Require declared coverage and tenant fairness. Test additive demand assumptions under batching. Compare offline perfect workload knowledge separately from online decisions.
