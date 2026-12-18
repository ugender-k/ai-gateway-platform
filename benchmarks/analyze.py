"""Recompute the paired expanded-v1 pilot from a private VM archive."""

import argparse
import hashlib
import json
import math
import zipfile
from collections import Counter
from pathlib import Path
from statistics import mean

SIZES = ("small", "large")
TASKS = {"addition": 100, "comparison": 100, "gsm8k": 200, "sst2": 200}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def metrics(rows):
    good = [r for r in rows if "error" not in r]
    for r in good:
        require(
            r["finish"] in ("stop", "length")
            and 0 < r["completion_tokens"] <= 512
            and 0 <= r["ttft_ms"] <= r["latency_ms"] < math.inf,
            "invalid completion",
        )
    result = {
        "count": len(rows),
        "failed": len(rows) - len(good),
        "length": sum(r["finish"] == "length" for r in good),
        "output_tokens": sum(r["completion_tokens"] for r in good),
    }
    for name in ("latency_ms", "ttft_ms"):
        values = sorted(r[name] for r in good)
        for pct in (50, 95):
            result[f"p{pct}_{name}"] = (
                round(values[math.ceil(len(values) * pct / 100) - 1], 2)
                if values
                else None
            )
    return result


def paired(a, b):
    require(
        len(a) == len(b) and len({r["case_id"] for r in a}) == len(a),
        "duplicate or missing cases",
    )
    for x, y in zip(a, b, strict=True):
        require(
            all(
                x[k] == y[k]
                for k in ("case_id", "task", "template", "prompt_sha256", "max_tokens")
            )
            and x["max_tokens"] == 512,
            "unpaired workload",
        )


def score(rows):
    return {
        **metrics(rows),
        **{k: sum(r[k] for r in rows) for k in ("correct", "normalized")},
    }


def analyze(path):
    with zipfile.ZipFile(path) as z:
        require(
            len(z.namelist()) == len(set(z.namelist())) == 6
            and sum(i.file_size for i in z.infolist()) < 32_000_000,
            "unexpected archive",
        )
        sha = json.loads(z.read("manifest.json"))["manifest_sha256"]
        runs = [
            list(map(json.loads, z.read(size + ".jsonl").splitlines()))
            for size in SIZES
        ]
        loads = [json.loads(z.read(size + "-load.json")) for size in SIZES]
    a, b = runs
    paired(a, b)
    require(Counter(r["template"] for r in a) == TASKS, "wrong sample counts")
    require(
        loads[0]["meta"]["serving"] == loads[1]["meta"]["serving"], "serving mismatch"
    )
    report = {
        "archive_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "manifest_sha256": sha,
        "models": {},
    }
    for size, rows, load, scale in zip(SIZES, runs, loads, ("1.5", "7"), strict=True):
        meta = load["meta"]
        require(
            meta["manifest_sha256"] == sha
            and meta["seed"] == 1729
            and meta["temperature"] == 0
            and meta["evaluator"] == "expanded-v1"
            and meta["model"] == f"Qwen/Qwen2.5-{scale}B-Instruct-AWQ",
            "unexpected profile",
        )
        for r in rows:
            require(
                all(r[k] == v for k, v in meta.items())
                and type(r["correct"]) is bool
                and type(r["normalized"]) is bool
                and (not r["correct"] or r["normalized"])
                and (
                    not r["normalized"] or ("error" not in r and r["finish"] == "stop")
                ),
                "inconsistent score or run",
            )
        windows = []
        for w, n in zip(load["windows"], (1, 2, 4), strict=True):
            paired(loads[0]["windows"][0]["rows"], w["rows"])
            require(
                w["workers"] == n
                and len(w["rows"]) == 12
                and 0 < w["seconds"] < math.inf,
                "invalid load window",
            )
            stats = metrics(w["rows"])
            util = [s["util_pct"] for s in w["samples"] if s["util_pct"] is not None]
            peak = max(
                (s["used_mib"] for s in w["samples"] if s["used_mib"] is not None),
                default=None,
            )
            windows.append(
                {
                    **stats,
                    "workers": n,
                    "tokens_per_second": round(
                        stats["output_tokens"] / w["seconds"], 2
                    ),
                    "gpu_pct": round(mean(util), 2) if util else None,
                    "peak_mib": peak,
                }
            )
        report["models"][size] = {
            "revision": meta["revision"],
            "overall": score(rows),
            "tasks": {t: score([r for r in rows if r["template"] == t]) for t in TASKS},
            "load": windows,
        }
    report["normalized_pairs"] = dict(
        Counter(
            (
                "both"
                if x["normalized"] and y["normalized"]
                else "small_only"
                if x["normalized"]
                else "large_only"
                if y["normalized"]
                else "neither"
            )
            for x, y in zip(a, b, strict=True)
        )
    )
    report["sentiment_policy"] = score(
        [x if x["template"] == "sst2" else y for x, y in zip(a, b, strict=True)]
    )
    return report


def chart(report):
    models = report["models"]
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 436" role="img" aria-label="Normalized accuracy and aggregate throughput for two Qwen models"><rect width="840" height="436" fill="#f8fafc"/><g font-family="sans-serif" font-size="14" fill="#102946">'
    ]

    def label(x, y, text, size=14):
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}">{text}</text>')

    label(24, 36, "Qwen2.5 Instruct AWQ   /   Paired VM pilot", 21)
    label(24, 84, "Normalized accuracy (%)", 17)
    label(440, 84, "Output tokens per second", 17)
    for i, (model, color) in enumerate(
        zip(models.values(), ("#00796b", "#3949ab"), strict=True)
    ):
        x = 570 + i * 125
        svg.append(f'<rect x="{x}" y="23" width="14" height="14" fill="{color}"/>')
        label(x + 21, 36, ("1.5B", "7B")[i])
        for column, (names, values, limit) in enumerate(
            [
                (
                    ["Addition", "Comparison", "GSM8K", "SST-2"],
                    [
                        100 * model["tasks"][t]["normalized"] / n
                        for t, n in TASKS.items()
                    ],
                    100,
                ),
                (
                    ["1 worker", "2 workers", "4 workers"],
                    [w["tokens_per_second"] for w in model["load"]],
                    300,
                ),
            ]
        ):
            for j, (name, value) in enumerate(zip(names, values, strict=True)):
                x = 24 + column * 416
                y = 110 + j * 70 + i * 21
                if not i:
                    label(x, y + 22, name)
                width = value * 210 / limit
                svg.append(
                    f'<rect x="{x + 98}" y="{y}" width="{width}" height="15" fill="{color}"/>'
                )
                label(x + 105 + width, y + 13, f"{value:g}")
    label(
        24,
        409,
        "600 scored prompts per model. Each load window contains 12 requests capped at 512 tokens.",
    )
    return "".join(svg) + "</g></svg>\n"


def math_validation(archive, directory):
    """Check aggregate reruns against the exact ordered pilot subset."""
    categories = ("match", "wrong", "unparsed", "truncated")
    results = {}
    with zipfile.ZipFile(archive) as z:
        for size in SIZES:
            rows = [json.loads(line) for line in z.read(size + ".jsonl").splitlines()]
            ids = [r["case_id"] for r in rows if r["template"] == "gsm8k"]
            require(len(ids) == len(set(ids)) == 200, "invalid math selection")
            selection = hashlib.sha256(json.dumps(ids[40:]).encode()).hexdigest()
            data = (directory / (size + "-gsm8k-validation.json")).read_bytes()
            run = json.loads(data)
            require(
                run["version"] == "numeric-v2"
                and run["meta"] == json.loads(z.read(size + "-load.json"))["meta"]
                and run["selection_sha256"] == selection,
                "validation profile or selection mismatch",
            )
            counts = run["counts"]
            require(
                set(counts) <= set(categories) | {"strict_correct"}
                and all(type(v) is int and v >= 0 for v in counts.values())
                and sum(counts.get(k, 0) for k in categories) == 160,
                "invalid validation counts",
            )
            parsed = counts.get("match", 0) + counts.get("wrong", 0)
            require(
                0 <= counts["strict_correct"] <= 160 - counts.get("truncated", 0),
                "invalid strict count",
            )
            results[size] = {
                "source_sha256": hashlib.sha256(data).hexdigest(),
                "selection_sha256": selection,
                "n": 160,
                "strict_correct": counts["strict_correct"],
                **{k: counts.get(k, 0) for k in categories},
                "parsed": parsed,
                "match_pct": 100 * counts.get("match", 0) / 160,
            }
    require(
        results["small"]["selection_sha256"] == results["large"]["selection_sha256"],
        "different selections",
    )
    return results


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--validation-dir", type=Path)
    args = cli.parse_args()
    result = analyze(args.archive)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "pilot.json").write_text(json.dumps(result, indent=2) + "\n")
    (args.out / "pilot.svg").write_text(chart(result))
    if args.validation_dir:
        summary = math_validation(args.archive, args.validation_dir)
        (args.out / "math-validation.json").write_text(
            json.dumps(summary, indent=2) + "\n"
        )
