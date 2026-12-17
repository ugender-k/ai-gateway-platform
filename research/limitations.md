# Threats to validity

One remote GPU permits sequential profiling. Replay does not validate simultaneous model serving, shared queues or load-dependent fallback. A model switch per live request is outside the proposed serving model. Mock endpoints validate orchestration only.

Public datasets may overlap pretraining. Two task families cannot establish SWE or general-purpose quality. Quantization, decoding, prompt format and tokenizer can confound model size. Version and stratify these factors. Calibration may drift. Missing user feedback is not random.

Continuous batching breaks simple per-request cost additivity. Fixed rental charges can persist even when demand falls. Report measured window utilization and explicit provisioning assumptions. Re-examine savings when policies change the batch mix.

## 17 December · Reliability evidence

Local two-process loopback timing, mock lease races and deterministic fault cases validate control flow only. The 500 ms event interval was injected. A client disconnect establishes local cleanup only. The Redis admission trial used independent CLI calls and a single isolated server. It does not establish multi-replica budget safety, provider cancellation, GPU savings, or throughput.

Shared admission races used real Redis and file-backed SQLite. SQLite serializes writers differently from PostgreSQL. Passing these tests does not establish PostgreSQL row-lock behavior. Settlement replay simulated reconnect rather than process termination. Synthetic token counts cannot establish GPU demand or commercial charges.

Event recovery evidence uses a mock broker and separate SQL crash injection. It does not measure real broker replication, failover, consumer rebalance or end-to-end production throughput. A projection must be scoped by version and migration cutover.
