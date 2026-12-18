# Benchmark protocol

Start with direct mock HTTP versus gateway, 250 ms mock delay and 128 input and output tokens. Sweep concurrency 1, 10, 50, 100, 250, 500 and 1000. Run both streaming modes. Use a 60 s warm-up and five independent 5 min trials per selected condition. Alternate run order, disable caches and hidden retries, isolate the generator and check its CPU, socket and scheduling limits. Add open-loop arrivals to expose queue growth. Publish offered, admitted, completed and failed counts.

Measure internal routing spans and gateway processing separately from paired client latency distributions. Targets are P95 below 10 ms for lightweight routing and below 20 ms gateway overhead under a declared workload. Test 1000 concurrent mock requests independently of those latency targets. No achieved performance is implied.

Compare synchronous and asynchronous telemetry, fixed and dynamic selection, cached and uncached execution, streaming modes and replica counts. Inject provider outage, client disconnect, slow reads, Kafka consumer crash and distributed quota races. Measure recovery time, replay duplicates, overspend, token throughput and dropped events. Require zero duplicated projection effects and no overspend caused by reservation races.

At implementation create benchmarks/workloads, datasets, configs, scripts, raw_results and plots. Retain immutable run IDs, hardware, OS, limits, revisions, seeds, workload hashes, time series, raw samples and excluded-run reasons. Keep large or sensitive files outside Git. See [study design](../../research/experimental_design.md).

## Short burst diagnostic

From the project root, choose fresh result paths for every run.

```bash
mkdir -p benchmarks/raw_results
uv run --locked python -m benchmarks.gateway_load benchmarks/raw_results/burst.jsonl
uv run --locked python -m benchmarks.gateway_load benchmarks/raw_results/queue.jsonl --queue
uv run --locked python -m benchmarks.gateway_load benchmarks/raw_results/burst.jsonl --summary
```

The harness starts ephemeral loopback processes. Allow more than 1,000
file descriptors per process. Each row records a single closed batch and
client-observed response codes or transport errors. Successful responses
must contain OK. Streams must finish with the terminal marker. Each arm gets
one warm request. Five passes alternate arm order with a 250 ms provider delay.
The short public ping fixture requests up to 128 tokens. The mock reports
128 tokens for buffered replies and sends two content events for streams.
There is no tokenizer or actual generation.

The summary prints streaming mode, offered width, arm, status counts and
the median of five nearest-rank successful-completion P95 values in ms.
The last two numbers are descriptive bootstrap endpoints from 2,000 resamples
of the five passes with seed 1729. Passes reuse processes, so the interval
does not capture independent host or deployment variation. A pass with no
successes suppresses the latency summary. Failures always remain in counts.
Do not interpret differences between marginal percentiles as request overhead.

The queue comparison fixes active slots at 64 and changes waiting slots
from 64 to 936 for a 1,000-request non-streaming burst. These settings only
apply to test children. The [replica checks](replica-lifecycle.md) exercise
process and provider failures separately.
