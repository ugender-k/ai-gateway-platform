#!/usr/bin/env bash
# Standalone direct-vLLM capacity sweep. Keep beside vllm-vm.sh.
set -euo pipefail
umask 077
here="$(cd "$(dirname "$0")" && pwd)"
action="${1:-}"
mode=capacity
case "$action" in
  queue16-*|queue32-*) mode="${action%%-*}"; action="${action#*-}" ;;
esac
case "$action" in
  small|large)
    if [[ $EUID == 0 && -n "${SUDO_USER:-}" && "$SUDO_USER" != root ]]; then
      echo "Run as your normal user. The launcher handles Docker sudo." >&2
      exit 1
    fi
    exports="$(bash "$here/vllm-vm.sh" env)"
    eval "$exports"
    : "${MODEL:?}" "${PROFILE_API_KEY:?}" "${PORT:?}" "${REVISION:?}" "${TOKENIZER:?}" "${SERVING:?}"
    ;;
  compare) ;;
  *) echo "Usage: bash vllm-capacity.sh [queue16-|queue32-]small|large|compare [directory]" >&2; exit 2 ;;
esac
python3 -u - "$action" "${2:-vm-$mode}" "$mode" <<'PY'
import hashlib
import http.client
import json
import math
import os
import platform
import random
import re
import subprocess
import sys
import threading
import time
import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean, median

MODELS = {
    "small": "Qwen/Qwen2.5-1.5B-Instruct-AWQ",
    "large": "Qwen/Qwen2.5-7B-Instruct-AWQ",
}
MODE = sys.argv[3] if __name__ == "__main__" else "capacity"
QUEUE = MODE in ("queue16", "queue32")
VERSION = MODE + "-v1"
SLOTS = (8, 16, 32) if QUEUE else (1, 2, 4, 8, 16)
LENGTHS = (512,) if QUEUE else (128, 512)
REPEATS = 3
N = 96 if QUEUE else 16
METRICS = {
    "num_requests_running": "running",
    "num_requests_waiting": "waiting",
    "kv_cache_usage_perc": "kv_fraction",
    "num_preemptions_total": "preemptions",
    "request_queue_time_seconds_sum": "queue_seconds",
    "request_queue_time_seconds_count": "queue_count",
}


def task(trial, cap, workers, index):
    return f"Exercise {trial}-{cap}-{workers}-{index}. Write a detailed 900-word tutorial about sorting algorithms with worked examples."


def plan():
    rng = random.Random(1729)
    for trial in range(1, REPEATS + 1):
        conditions = [(cap, w) for cap in LENGTHS for w in SLOTS]
        rng.shuffle(conditions)
        for cap, w in conditions:
            prompts = [task(trial, cap, w, i) for i in range(N)]
            yield {
                "trial": trial,
                "cap": cap,
                "workers": w,
                "workload": hashlib.sha256(json.dumps(prompts).encode()).hexdigest(),
            }


def connect(timeout):
    return http.client.HTTPConnection(
        "127.0.0.1", int(os.environ["PORT"]), timeout=timeout
    )


def headers():
    return {
        "Authorization": "Bearer " + os.environ["PROFILE_API_KEY"],
        "Content-Type": "application/json",
    }


def stream(response, start):
    first = last = finish = tokens = None
    chunks = 0
    for line in response:
        if not line.startswith(b"data:"):
            continue
        data = line[5:].strip()
        if data == b"[DONE]":
            break
        obj = json.loads(data)
        if obj.get("model") != os.environ["MODEL"] or "error" in obj:
            raise ValueError
        if obj.get("usage"):
            tokens = obj["usage"]["completion_tokens"]
        for choice in obj["choices"]:
            if choice["delta"].get("content"):
                last = time.perf_counter() - start
                if first is None:
                    first = last
                chunks += 1
            finish = choice.get("finish_reason") or finish
    else:
        raise EOFError
    if (
        first is None
        or type(tokens) != int
        or tokens < 1
        or finish not in ("length", "stop")
    ):
        raise ValueError
    return {
        "tokens": tokens,
        "finish": finish,
        "ttft_ms": 1000 * first,
        "tpot_ms": 1000 * (last - first) / (tokens - 1)
        if tokens > 1 and chunks > 1
        else None,
    }


def infer(prompt, cap):
    conn = connect(180)
    start = time.perf_counter()
    try:
        payload = {
            "model": os.environ["MODEL"],
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
            "seed": 1729,
            "ignore_eos": True,
            "max_tokens": cap,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        conn.request("POST", "/v1/chat/completions", json.dumps(payload), headers())
        response = conn.getresponse()
        row = (
            stream(response, start)
            if response.status == 200
            else {"error": f"http_{response.status}"}
        )
    except (
        OSError,
        EOFError,
        http.client.HTTPException,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
    ) as exc:
        row = {"error": type(exc).__name__}
    finally:
        conn.close()
    row["latency_ms"] = 1000 * (time.perf_counter() - start)
    return row


def parse_metrics(text):
    values = {}
    for line in text.splitlines():
        match = re.fullmatch(
            r"vllm:(\w+)(?:\{.*\})?\s+([^\s]+)(?:\s+\d+)?", line.strip()
        )
        if not match or match[1] not in METRICS:
            continue
        key = METRICS[match[1]]
        value = float(match[2])
        if math.isfinite(value) and value >= 0:
            values[key] = (
                max(values.get(key, 0), value)
                if key == "kv_fraction"
                else values.get(key, 0) + value
            )
    return values


def scrape():
    conn = connect(3)
    try:
        conn.request("GET", "/metrics", headers=headers())
        response = conn.getresponse()
        return parse_metrics(response.read().decode()) if response.status == 200 else {}
    except (OSError, ValueError, http.client.HTTPException):
        return {}
    finally:
        conn.close()


def gpu_query(fields):
    # Avoid passing credentials to the monitoring subprocess.
    return subprocess.check_output(
        [
            "nvidia-smi",
            "-i",
            os.environ["SERVING"].split(";gpu=")[-1],
            "--query-gpu=" + fields,
            "--format=csv,noheader,nounits",
        ],
        stderr=subprocess.DEVNULL,
        text=True,
        timeout=3,
        env={"PATH": os.environ["PATH"]},
    ).strip()


def observe(stop, samples, start):
    while not stop.is_set():
        sample = scrape()
        try:
            gpu = gpu_query("utilization.gpu,memory.used,memory.total").split(",")
            for k, v in zip(("util_pct", "used_mib", "total_mib"), gpu):
                if v.strip().isdigit():
                    sample[k] = int(v)
        except (OSError, subprocess.SubprocessError):
            pass
        if not stop.is_set():
            samples.append({"seconds": time.perf_counter() - start, **sample})
        stop.wait(0.5)


def window(spec):
    before = scrape()
    stop = threading.Event()
    samples = []
    start = time.perf_counter()
    monitor = threading.Thread(target=observe, args=(stop, samples, start))
    monitor.start()

    def send(i):
        offset = time.perf_counter() - start
        row = infer(task(spec["trial"], spec["cap"], spec["workers"], i), spec["cap"])
        return {**row, "start_s": offset, "end_s": time.perf_counter() - start}

    try:
        with ThreadPoolExecutor(max_workers=spec["workers"]) as pool:
            rows = list(pool.map(send, range(N)))
    finally:
        seconds = time.perf_counter() - start
        stop.set()
        monitor.join()
    return {
        **spec,
        "seconds": seconds,
        "before": before,
        "after": scrape(),
        "rows": rows,
        "samples": samples,
        "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def summarize(w):
    def delta(key):
        a, b = w["before"].get(key), w["after"].get(key)
        return b - a if a is not None and b is not None and b >= a else None

    def sample(key, fn):
        values = [s[key] for s in w["samples"] if key in s]
        return round(fn(values), 3) if values else None

    good = [r for r in w["rows"] if "error" not in r]
    failures = N - len(good)
    short = sum(r["tokens"] != w["cap"] for r in good)
    queue = delta("queue_seconds")
    spans = [r for r in w["rows"] if "start_s" in r]
    overlap = max(
        (sum(r["start_s"] <= s["start_s"] < r["end_s"] for r in spans) for s in spans),
        default=None,
    )
    result = {
        "peak_client_inflight": overlap,
        "failed": failures,
        "off_target": short,
        "tokens_per_second": round(sum(r["tokens"] for r in good) / w["seconds"], 2),
        "peak_running": sample("running", max),
        "peak_waiting": sample("waiting", max),
        "peak_kv_fraction": sample("kv_fraction", max),
        "mean_gpu_pct": sample("util_pct", mean),
        "peak_mib": sample("used_mib", max),
        "preemptions": delta("preemptions"),
        "mean_queue_ms": round(queue * 1000 / N, 3)
        if queue is not None and delta("queue_count") == N
        else None,
    }
    for k in ("ttft_ms", "latency_ms", "tpot_ms"):
        values = sorted(r[k] for r in good if r[k] is not None)
        for pct in (50, 95):
            result[f"p{pct}_{k}"] = (
                round(values[math.ceil(len(values) * pct / 100) - 1], 3)
                if values
                else None
            )
    return result


def metadata(size):
    env = os.environ
    if env["MODEL"] != MODELS[size]:
        raise SystemExit("Wrong model")
    if QUEUE and f";seqs={MODE[5:]};" not in env["SERVING"]:
        raise SystemExit("Wrong server sequence limit for " + MODE)
    if not QUEUE and not re.search(r";seqs=(4|16);", env["SERVING"]):
        raise SystemExit("Expected 16 slots or 4-slot control")
    try:
        device = gpu_query("name,driver_version,memory.total")
    except (OSError, subprocess.SubprocessError):
        device = None
    return {
        "model": env["MODEL"],
        "revision": env["REVISION"],
        "tokenizer": env["TOKENIZER"],
        "serving": env["SERVING"],
        "device": device,
        "system": platform.system(),
        "python": platform.python_version(),
        "version": VERSION,
        "seed": 1729,
        "temperature": 0,
        "ignore_eos": True,
    }


def verify(run, size):
    meta = run["meta"]
    if meta["model"] != MODELS[size] or meta["version"] != VERSION:
        raise SystemExit("Profile mismatch")
    specs = list(plan())
    if len(run["windows"]) > len(specs):
        raise SystemExit("Unexpected extra windows")
    for w, spec in zip(run["windows"], specs):
        if (
            any(w[k] != v for k, v in spec.items())
            or len(w["rows"]) != N
            or not 0 < w["seconds"] < math.inf
        ):
            raise SystemExit("Invalid window or schedule")
    return len(run["windows"])


def run_model(root, size):
    meta = metadata(size)
    if root.name == "vm-capacity" and ";seqs=16;" not in meta["serving"]:
        raise SystemExit(
            "Restart with MAX_NUM_SEQS=16 or provide a separate control directory."
        )
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = root / (size + ".json")
    run = (
        json.loads(path.read_text()) if path.exists() else {"meta": meta, "windows": []}
    )
    if meta != run["meta"]:
        raise SystemExit("Settings changed. Choose a fresh directory.")
    completed = verify(run, size)
    specs = list(plan())
    print(meta["model"], meta["serving"], "completed", completed, "of", len(specs))
    if completed == len(specs):
        return
    other = root / ("large.json" if size == "small" else "small.json")
    if (
        other.exists()
        and json.loads(other.read_text())["meta"]["serving"] != meta["serving"]
    ):
        raise SystemExit("Other model used different serving settings")
    warm = infer("Explain binary search in 200 words.", 32)
    if warm.get("tokens") != 32:
        raise SystemExit(
            "Fixed-length warmup failed: " + warm.get("error", "token count mismatch")
        )
    print("Available counters:", sorted(scrape()))
    for i, spec in enumerate(specs[completed:], completed + 1):
        w = window(spec)
        run["windows"].append(w)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(run))
        temp.replace(path)
        stats = summarize(w)
        print(
            i,
            "/",
            len(specs),
            "workers",
            spec["workers"],
            "tokens",
            spec["cap"],
            "tok/s",
            stats["tokens_per_second"],
            "failed",
            stats["failed"],
            "off target",
            stats["off_target"],
        )
        if stats["failed"] == N:
            raise SystemExit(
                "Window failed. Evidence retained. Check server before resuming."
            )


def compare(root):
    runs = {}
    report = {}
    for size in MODELS:
        run = json.loads((root / (size + ".json")).read_text())
        if verify(run, size) != len(list(plan())):
            raise SystemExit("Incomplete sweep")
        runs[size] = run
        grouped = defaultdict(list)
        for w in run["windows"]:
            grouped[(w["cap"], w["workers"])].append(summarize(w))
        report[size] = []
        for (cap, workers), trials in sorted(grouped.items()):
            rates = [
                t["tokens_per_second"]
                for t in trials
                if not t["failed"] and not t["off_target"]
            ]
            report[size].append(
                {
                    "cap": cap,
                    "workers": workers,
                    "trials": trials,
                    "median_tokens_per_second": median(rates)
                    if len(rates) == REPEATS
                    else None,
                }
            )
    for key in (
        "serving",
        "device",
        "system",
        "python",
        "seed",
        "temperature",
        "ignore_eos",
    ):
        if runs["small"]["meta"][key] != runs["large"]["meta"][key]:
            raise SystemExit("Different profiles: " + key)
    path = root / (MODE + "-results.zip")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for size, run in runs.items():
            z.writestr(size + ".json", json.dumps(run))
        z.writestr("summary.json", json.dumps(report, indent=2))
    print(path)


if __name__ == "__main__":
    action, folder = sys.argv[1:3]
    if action == "compare":
        compare(Path(folder))
    else:
        run_model(Path(folder), action)
PY
