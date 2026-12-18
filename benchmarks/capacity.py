"""Audit a complete capacity-v1 archive without extracting private files."""

import argparse
import hashlib
import json
import math
import random
import zipfile
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

SIZES = {"small": "1.5", "large": "7"}
WORKERS = (1, 2, 4, 8, 16)
CAPS = (128, 512)


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def schedule(n):
    caps, workers = (CAPS, WORKERS) if n == 16 else ((512,), (8, 16, 32))
    rng = random.Random(1729)
    for trial in (1, 2, 3):
        conditions = [(cap, w) for cap in caps for w in workers]
        rng.shuffle(conditions)
        for cap, w in conditions:
            prompts = [
                f"Exercise {trial}-{cap}-{w}-{i}. Write a detailed 900-word tutorial about sorting algorithms with worked examples."
                for i in range(n)
            ]
            yield (
                trial,
                cap,
                w,
                hashlib.sha256(json.dumps(prompts).encode()).hexdigest(),
            )


def trial_stats(window, spec, n):
    rows = window["rows"]
    seconds = window["seconds"]
    check(
        tuple(window[k] for k in ("trial", "cap", "workers", "workload")) == spec,
        "unexpected schedule or prompt hash",
    )
    check(len(rows) == n and 0 < seconds < math.inf, "invalid window")
    for row in rows:
        check(
            "error" not in row
            and row["tokens"] == window["cap"]
            and row["finish"] == "length",
            "requires complete fixed-length requests",
        )
        check(
            0 <= row["start_s"] < row["end_s"] <= seconds
            and 0 < row["ttft_ms"] <= row["latency_ms"] <= seconds * 1000
            and (row["tpot_ms"] is None or 0 < row["tpot_ms"] < math.inf),
            "invalid request timing",
        )
    overlap = max(
        sum(r["start_s"] <= x["start_s"] < r["end_s"] for r in rows) for x in rows
    )
    check(overlap <= window["workers"], "impossible overlap")
    out = {
        "failed": 0,
        "off_target": 0,
        "peak_client_inflight": overlap,
        "tokens_per_second": round(sum(r["tokens"] for r in rows) / seconds, 2),
    }
    for field in ("ttft_ms", "tpot_ms", "latency_ms"):
        values = sorted(r[field] for r in rows if r[field] is not None)
        for pct in (50, 95):
            out[f"p{pct}_{field}"] = (
                round(values[math.ceil(pct * len(values) / 100) - 1], 3)
                if values
                else None
            )
    for name, key, fn in (
        ("mean_gpu_pct", "util_pct", mean),
        ("peak_kv_fraction", "kv_fraction", max),
        ("peak_mib", "used_mib", max),
        ("peak_running", "running", max),
        ("peak_waiting", "waiting", max),
    ):
        values = [s[key] for s in window["samples"] if key in s]
        out[name] = round(fn(values), 3) if values else None

    def delta(key):
        a, b = window["before"].get(key), window["after"].get(key)
        return b - a if a is not None and b is not None and b >= a else None

    out["preemptions"] = delta("preemptions")
    queue = delta("queue_seconds")
    out["mean_queue_ms"] = (
        round(queue * 1000 / n, 3)
        if queue is not None and delta("queue_count") == n
        else None
    )
    return out


def audit(path):
    with zipfile.ZipFile(path) as z:
        check(
            sorted(z.namelist()) == ["large.json", "small.json", "summary.json"]
            and sum(i.file_size for i in z.infolist()) < 32_000_000,
            "invalid archive",
        )
        summary = json.loads(z.read("summary.json"))
        runs = {size: json.loads(z.read(size + ".json")) for size in SIZES}
    report = {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "models": {}}
    version = runs["small"]["meta"]["version"]
    check(version in ("capacity-v1", "queue16-v1", "queue32-v1"), "unknown protocol")
    n = 16 if version == "capacity-v1" else 96
    if n == 96:
        check(
            f";seqs={version[5:7]};" in runs["small"]["meta"]["serving"],
            "wrong sequence limit",
        )
    report["protocol"] = version
    for size, scale in SIZES.items():
        meta = runs[size]["meta"]
        check(
            meta["version"] == version
            and meta["model"] == f"Qwen/Qwen2.5-{scale}B-Instruct-AWQ"
            and meta["seed"] == 1729
            and meta["temperature"] == 0
            and meta["ignore_eos"] is True
            and meta["revision"]
            and meta["tokenizer"],
            "invalid model or decoding",
        )
        check(
            all(
                meta[k] == runs["small"]["meta"][k]
                for k in ("device", "serving", "system", "python")
            ),
            "different environments",
        )
        groups = defaultdict(list)
        windows = runs[size]["windows"]
        for window, spec in zip(windows, schedule(n), strict=True):
            groups[spec[1:3]].append(trial_stats(window, spec, n))
        cells = []
        for (cap, w), saved in zip(sorted(groups), summary[size], strict=True):
            trials = groups[cap, w]
            rates = [t["tokens_per_second"] for t in trials]
            check(
                saved
                == {
                    "cap": cap,
                    "workers": w,
                    "trials": trials,
                    "median_tokens_per_second": median(rates),
                },
                "summary disagrees with measurements",
            )
            metrics = {
                k: round(median(t[k] for t in trials), 3)
                if all(t[k] is not None for t in trials)
                else None
                for k in trials[0]
            }
            cells.append(
                {"cap": cap, "workers": w, "trial_rates": rates, "median": metrics}
            )
        report["models"][size] = {
            "revision": meta["revision"],
            "elapsed_s": round(sum(w["seconds"] for w in windows), 3),
            "samples": sum(len(w["samples"]) for w in windows),
            "conditions": cells,
        }
    return report


def figure(report):
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 860 405" role="img" aria-label="Throughput and time to first content for 512-token generations"><rect width="860" height="405" fill="#f7fafc"/><g font-family="sans-serif" fill="#142e46">'
    ]

    def label(x, y, s, size=13):
        parts.append(f'<text x="{x}" y="{y}" font-size="{size}">{s}</text>')

    label(24, 34, "Direct vLLM capacity   /   512 output tokens", 22)
    for i, (name, metric, maximum) in enumerate(
        [
            ("Output tokens / second", "tokens_per_second", 1100),
            ("P95 first content (ms)", "p95_ttft_ms", 110),
        ]
    ):
        x = 24 + 425 * i
        label(x, 79, name, 17)
        queue = report["protocol"] != "capacity-v1"
        maximum = max(
            maximum,
            1.05
            * max(
                c["median"][metric]
                for model in report["models"].values()
                for c in model["conditions"]
                if c["cap"] == 512
            ),
        )
        for j, w in enumerate((8, 16, 32) if queue else WORKERS):
            y = 102 + j * 50
            label(x, y + 20, f"{w}×")
            for k, (size, color) in enumerate(
                [("small", "#04796e"), ("large", "#3e4bad")]
            ):
                cell = next(
                    c
                    for c in report["models"][size]["conditions"]
                    if c["cap"] == 512 and c["workers"] == w
                )
                v = cell["median"][metric]
                width = 260 * v / maximum
                parts.append(
                    f'<rect x="{x + 38}" y="{y + 17 * k}" width="{width}" height="14" fill="{color}"/>'
                )
                label(x + 44 + width, y + 12 + 17 * k, f"{v:,.1f}")
    for x, color, name in [(605, "#04796e", "1.5B"), (706, "#3e4bad", "7B")]:
        parts.append(f'<rect x="{x}" y="21" width="14" height="14" fill="{color}"/>')
        label(x + 22, 34, name, 15)
    label(
        24,
        378,
        f"{report['protocol']} · Medians of three 96-request windows per client concurrency."
        if queue
        else "Rows show client workers. Values are medians of three 16-request windows. Each window’s P95 is its maximum.",
    )
    return "".join(parts) + "</g></svg>\n"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    data = audit(args.archive)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "capacity.json").write_text(json.dumps(data, indent=2) + "\n")
    (args.out / "capacity.svg").write_text(figure(data))
