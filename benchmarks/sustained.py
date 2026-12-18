"""Paired fixed-rate loopback trials. No external endpoints or credentials."""

import argparse
import asyncio
import hashlib
import json
import math
import platform
import resource
import secrets
import statistics
import subprocess
import time
from collections import Counter
from contextlib import ExitStack
from pathlib import Path

import httpx

from benchmarks.gateway_load import CHAT, PATH
from tests.smoke.tcp_smoke import server


def percentile(values):
    return sorted(values)[math.ceil(0.95 * len(values)) - 1] if values else None


async def trial(out, trial_id, rate, seconds, warmup):
    key = secrets.token_hex(32)
    with ExitStack() as stack:

        def mock():
            return stack.enter_context(
                server(
                    "services.mock_provider:app", MOCK_DELAY_MS="250", MOCK_TOKENS="128"
                )
            )

        direct = mock()
        gateway = stack.enter_context(
            server(
                "ai_gateway.main:create_app",
                UPSTREAM_URL=mock() + "/v1",
                GATEWAY_KEY=key,
                MAX_ATTEMPTS="1",
            )
        )
        pending = set()
        peak = 0
        async with httpx.AsyncClient(
            trust_env=False,
            timeout=10,
            limits=httpx.Limits(max_connections=512, max_keepalive_connections=128),
            headers={"Authorization": "Bearer " + key},
        ) as client:

            async def send(arm, url, index, due):
                start = time.perf_counter()
                try:
                    response = await client.post(url + PATH, json=CHAT)
                    status = str(response.status_code)
                    if status == "200":
                        obj = response.json()
                        if (
                            obj["choices"][0]["message"]["content"] != "OK"
                            or obj["usage"]["completion_tokens"] != 128
                        ):
                            status = "invalid"
                except httpx.HTTPError as exc:
                    status = type(exc).__name__
                out.write(
                    json.dumps(
                        [
                            trial_id,
                            index,
                            arm,
                            status,
                            round((start - due) * 1000, 3),
                            round((time.perf_counter() - start) * 1000, 3),
                        ]
                    )
                    + "\n"
                )

            cpu = time.process_time()
            origin = time.perf_counter()
            async with asyncio.TaskGroup() as tasks:
                for index in range(-warmup * rate, seconds * rate):
                    due = origin + warmup + index / rate
                    await asyncio.sleep(max(0, due - time.perf_counter()))
                    arms = [("direct", direct), ("gateway", gateway)]
                    if (index + trial_id) % 2:
                        arms.reverse()
                    for arm, url in arms:
                        if len(pending) >= 512:
                            out.write(
                                json.dumps(
                                    [
                                        trial_id,
                                        index,
                                        arm,
                                        "generator_limit",
                                        None,
                                        None,
                                    ]
                                )
                                + "\n"
                            )
                            continue
                        task = tasks.create_task(send(arm, url, index, due))
                        pending.add(task)
                        task.add_done_callback(pending.discard)
                    peak = max(peak, len(pending))
                    if index % rate == 0:
                        out.flush()
        metrics = {
            "trial": trial_id,
            "peak_tasks": peak,
            "cpu_seconds": time.process_time() - cpu,
            "elapsed_seconds": time.perf_counter() - origin,
        }
        print(json.dumps(metrics), file=out, flush=True)
        print(metrics, flush=True)


def summarize(path):
    with path.open() as f:
        config = json.loads(next(f))
        rows = {}
        finished = set()
        for line in f:
            row = json.loads(line)
            if isinstance(row, dict):
                finished.add(row["trial"])
                continue
            trial_id, index, arm, status, lag, elapsed = row
            key = (trial_id, index, arm)
            if key in rows:
                raise ValueError("duplicate observation")
            rows[key] = (status, lag, elapsed)
    trials = config["trials"]
    n = config["seconds"] * config["rate"]
    warm = config["warmup"] * config["rate"]
    if finished != set(range(trials)) or len(rows) != 2 * (n + warm) * trials:
        raise ValueError("incomplete trial")
    tails = []
    for t in range(trials):
        pairs = []
        for arm in ("direct", "gateway"):
            data = [rows[t, i, arm] for i in range(-warm, n)]
            measured = data[warm:]
            print(
                t,
                arm,
                "warmup",
                dict(Counter(r[0] for r in data[:warm])),
                "measured",
                dict(Counter(r[0] for r in measured)),
                "lag p95",
                percentile([r[1] for r in measured if r[1] is not None]),
                "latency p95",
                percentile([r[2] for r in measured if r[0] == "200"]),
            )
        for i in range(n):
            a, b = rows[t, i, "direct"], rows[t, i, "gateway"]
            if a[0] == b[0] == "200":
                pairs.append(round(b[2] - a[2], 3))
        tail = percentile(pairs)
        print(t, "paired", len(pairs), "delta p95 ms", tail)
        tails.append(tail)
    if None not in tails:
        print("median paired p95 ms", statistics.median(tails))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--summary", action="store_true")
    parser.add_argument("--trials", type=int, default=5)
    parser.add_argument("--seconds", type=int, default=300)
    parser.add_argument("--warmup", type=int, default=60)
    parser.add_argument("--rate", type=int, default=40)
    args = parser.parse_args()
    if not args.summary:
        if min(args.rate, args.seconds, args.trials) < 1 or args.warmup < 0:
            parser.error("Invalid run size")
        with args.path.open("x") as out:
            meta = {
                "revision": subprocess.check_output(
                    ["git", "rev-parse", "HEAD"], text=True
                ).strip(),
                "host": platform.platform(),
                "python": platform.python_version(),
                "fd_limit": resource.getrlimit(resource.RLIMIT_NOFILE)[0],
                "workload": hashlib.sha256(json.dumps(CHAT).encode()).hexdigest(),
                "started": time.time(),
                "rate": args.rate,
                "seconds": args.seconds,
                "trials": args.trials,
                "warmup": args.warmup,
            }
            print(json.dumps(meta), file=out, flush=True)
            for t in range(args.trials):
                asyncio.run(trial(out, t, args.rate, args.seconds, args.warmup))
    summarize(args.path)


if __name__ == "__main__":
    main()
