# Benchmark protocol

Start with direct mock HTTP versus gateway, 250 ms mock delay and 128 input and output tokens. Sweep concurrency 1, 10, 50, 100, 250, 500 and 1000. Run both streaming modes. Use a 60 s warm-up and five independent 5 min trials per selected condition. Alternate run order, disable caches and hidden retries, isolate the generator and check its CPU, socket and scheduling limits. Add open-loop arrivals to expose queue growth. Publish offered, admitted, completed and failed counts.

Measure internal routing spans and gateway processing separately from paired client latency distributions. Targets are P95 below 10 ms for lightweight routing and below 20 ms gateway overhead under a declared workload. Test 1000 concurrent mock requests independently of those latency targets. No achieved performance is implied.

Compare synchronous and asynchronous telemetry, fixed and dynamic selection, cached and uncached execution, streaming modes and replica counts. Inject provider outage, client disconnect, slow reads, Kafka consumer crash and distributed quota races. Measure recovery time, replay duplicates, overspend, token throughput and dropped events. Require zero duplicated projection effects and no overspend caused by reservation races.

At implementation create benchmarks/workloads, datasets, configs, scripts, raw_results and plots. Retain immutable run IDs, hardware, OS, limits, revisions, seeds, workload hashes, time series, raw samples and excluded-run reasons. Keep large or sensitive files outside Git. See [study design](../../research/experimental_design.md).
