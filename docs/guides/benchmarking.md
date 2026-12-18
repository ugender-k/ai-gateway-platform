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

## Sustained paired arrivals

Run from the repository root on a Unix host. Default duration is about
30 minutes. Each trial starts two independent mock processes and a gateway.
Both paths receive 40 requests per second for a 60-second warm-up followed
by 300 measured seconds. Five trials restart all three processes. The
generator alternates which member of each pair is scheduled first. It
schedules against monotonic deadlines independently of response times.

```bash
mkdir -p benchmarks/raw_results
uv run --locked python -m benchmarks.sustained benchmarks/raw_results/sustained.jsonl
uv run --locked python -m benchmarks.sustained benchmarks/raw_results/sustained.jsonl --summary
```

Use a fresh file for each run. A quick installation check can use
`--trials 1 --warmup 1 --seconds 2`. The mock sleeps 250 ms, answers OK
and reports 128 completion tokens. The prompt is ping. Both clients use
the same HTTP connection pool, with no retries or cache. The generator
records a missed dispatch when 512 tasks are already outstanding.

The first JSON line identifies the host, revision and settings. Observations
record trial, scheduled index, arm, HTTP status or failure, dispatch lag in ms,
and elapsed time in ms. Negative indices mark warm-up. The final object in
each trial records generator CPU time, wall time and peak outstanding tasks.
The summary counts failures in each arm. It calculates the nearest-rank P95
of gateway minus direct elapsed time using only pairs with two valid successes,
then reports the median across trials. Inspect both success counts and
dispatch lag alongside latency. This measures client-visible differences
including scheduling, HTTP, mock jitter and gateway work. It cannot isolate
internal gateway processing or establish performance at saturation.

Regenerate the five-trial chart from the original sustained run. The
renderer requires all 60,000 pairs and the published workload scale.

```bash
uv run --locked python -m benchmarks.plot_sustained benchmarks/raw_results/sustained-001.jsonl research/figures/sustained.svg
```
