# How much latency does a gateway add, and when should it route to a smaller model?

The local gateway added a median trial P95 of **3.556 ms** in a controlled
mock experiment. The calibrated routing pilot lost five normalized answers
relative to fixed 7B on 240 evaluation prompts. These findings support
keeping the static deployment and measuring model selection offline.

## Request path

The [gateway](../docs/architecture/system_design.md) checks identity and
request shape before dispatch. In shared mode a Redis lease limits concurrent
work and a SQL reservation protects the generated-token budget. The outbox
keeps broker delivery outside the request path. A crash after dispatch
can leave usage unknown. Retaining that reservation protects the budget
while reducing immediately available capacity.

## Latency and capacity

![Five paired mock trials with P95 differences ranging from 3.350 to 3.618 milliseconds](figures/sustained.svg)

Each trial used fresh local processes and a 60-second warm-up, then five
minutes at 40 requests/s per path. Both mock providers delayed responses
by 250 ms. All 60,000 measured pairs completed. We subtracted direct elapsed
time from gateway elapsed time for each pair before computing P95. The
largest P95 scheduling lag was 2.854 ms. These measurements include local
HTTP and scheduling effects. They omit shared accounting and real inference.

In a separate five-burst comparison, raising waiting slots from 64 to 936
increased completions from 1,151 to 4,999 out of 5,000 per arm. The median
successful batch P95 rose from 1.084 to 4.969 seconds. Rejections change
the population being timed. Increasing the queue without a deadline and
memory budget risks replacing explicit rejection with slow responses.
The defaults remain unchanged.

## Model selection

The [pilot](predictive.md) used Qwen2.5 1.5B and 7B AWQ on a 16 GB
L40-16Q profile. The models ran sequentially. We split 600 prompts into
240 training, 60 calibration, 60 threshold selection and 240 evaluation cases.

| Policy | Small calls | Normalized matches | Output tokens |
|---|---:|---:|---:|
| Fixed 7B | 0 | 224 | 19,533 |
| Matched random | 76 | 196 | 19,750 |
| Calibrated predictor | 76 | 219 | 19,533 |

The predictor sent only sentiment prompts to 1.5B. Its paired difference
was −2.083 percentage points with a descriptive stratified bootstrap
interval of −4.167 to −0.417. The lower bound misses the proposed −2-point
margin. Equal token totals do not establish equal accelerator cost.
The [capacity measurements](capacity.md) use a different workload and
cannot supply missing per-request GPU time.

## Reliability and reproducibility

In three process trials, streams finished during graceful shutdown.
A midstream kill retained eight unconfirmed tokens. A replacement refused
a two-token reservation when one remained. A separate same-image container
test verified peer service during shutdown and replacement after a hard kill.
Neither experiment establishes multi-host failover.

See the [results register](results.md) for raw artifact identifiers, failure
counts and interval methods. The [protocol](../docs/guides/benchmarking.md)
describes reproduction.

## Frozen policy on 600 new prompts

We replayed paired Qwen2.5 AWQ outputs with the pilot policy fixed. The
predictor matched 549 normalized answers against 545 for fixed 7B and 484
for random routing with the same 188 small calls. The paired 95% interval
for the difference from 7B was −0.833 to +2.167 percentage points. It
cleared the −2 point margin and included zero. All small calls were
sentiment cases. The 15.67% reduction assumes fixed prices of one and two
units per request. Both the predictor and fixed 7B generated 49,299 tokens.

Each model completed six authorized tool lookups and denied two requests.
Across 20 serial pairs per model and response mode, all 80 pairs completed.
The paired P95 elapsed-time differences ranged from 34.99 to 56.59 ms,
above the 20 ms target. These measurements include inference variability.
See the [per-model comparison](https://ugender-k.github.io/meterlatch/#holdout).
