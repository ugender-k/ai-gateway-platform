"""Seeded offline stress fixture. No inference, network calls or GPU measurements."""

import argparse
import csv
import hashlib
import json
import platform
import random
import sys
from dataclasses import asdict
from pathlib import Path
from statistics import fmean
from time import perf_counter_ns

from ai_gateway.profiling import Observation, mixture_probability, summarize
from ai_gateway.routing import Candidate, Policy, RequestFacts, select

SEED = 1729
POLICY = Policy("sim-v1", 59, 0.60, 0.85, 500, 60, 5)
MODELS = ("compact-sim", "large-sim")


def matrix():
    rng = random.Random(SEED)
    rows = []
    for split, n in (("profile", 60), ("dev", 20), ("test", 20)):
        for task in ("simple", "complex"):
            for i in range(n):
                length = rng.choice([32, 64, 128, 256])
                row = {
                    "id": f"{split}-{task}-{i}",
                    "split": split,
                    "task": task,
                    "length": length,
                }
                for model in MODELS:
                    small = model == MODELS[0]
                    # Deliberate cost shift: compact improves on complex after profiling.
                    demand = (
                        (1 if task == "simple" else (5 if split == "profile" else 3))
                        if small
                        else 4
                    )
                    q = (0.94 if task == "simple" else 0.79) if small else 0.97
                    valid = rng.random() > 0.01
                    row[model] = asdict(
                        Observation(
                            valid,
                            valid and rng.random() < q,
                            round(rng.uniform(30, 120) * demand**0.5, 3),
                            round(demand * rng.uniform(0.94, 1.06), 4),
                        )
                    )
                rows.append(row)
    return rows


def dump(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def run(out):
    out.mkdir(parents=True, exist_ok=False)
    rows = matrix()
    dump(out / "matrix.json", rows)
    profiles = {}
    for task in ("simple", "complex"):
        for model in MODELS:
            observed = [
                Observation(**r[model])
                for r in rows
                if r["split"] == "profile" and r["task"] == task
            ]
            profiles[task, model] = summarize(observed, model, 100)
    dump(
        out / "profiles.json",
        {f"{t}/{m}": asdict(e) if e else None for (t, m), e in profiles.items()},
    )

    def features(r):
        return (
            RequestFacts(101, 64, 1000),
            tuple(
                Candidate(m, m, m, 4096, r["length"], 101, 1, profiles[r["task"], m])
                for m in MODELS
            ),
        )

    dev = [r for r in rows if r["split"] == "dev"]
    test = [r for r in rows if r["split"] == "test"]

    def plan(inputs, rule):
        picks = []
        for i, (x, candidates) in enumerate(inputs):
            d = select(POLICY, x, candidates)
            choice = rule(i, x, d)
            picks.append(choice if choice in d.eligible else None)
        return picks

    def score(samples, picks):
        selected = [r[m] for r, m in zip(samples, picks, strict=True) if m]
        return {
            "admitted": len(selected),
            "completed": sum(s["valid"] for s in selected),
            "correct": sum(s["correct"] for s in selected),
            "success_per_arrival": sum(s["correct"] for s in selected) / len(samples),
            "mean_simulated_gpu_ms": fmean(s["gpu_ms"] for s in selected)
            if selected
            else None,
        }

    dev_inputs = list(map(features, dev))
    costs = [score(dev, [m] * len(dev))["mean_simulated_gpu_ms"] for m in MODELS]
    target = score(dev, plan(dev_inputs, lambda i, x, d: d.selected))[
        "mean_simulated_gpu_ms"
    ]
    common = all(len(select(POLICY, *args).eligible) == 2 for args in dev_inputs)
    p = mixture_probability(*costs, target) if common and target is not None else None
    inputs = list(map(features, test))
    coins = [random.Random(SEED + 100 + i).random() for i in range(len(test))]
    rules = {
        "fixed_compact": lambda i, x, d: MODELS[0],
        "fixed_large": lambda i, x, d: MODELS[1],
        "round_robin": lambda i, x, d: MODELS[i % 2],
        "uniform": lambda i, x, d: MODELS[int(coins[i] < 0.5)],
        "length": lambda i, x, d: MODELS[int(x.max_tokens + cand_lengths[i] > 160)],
        "task": lambda i, x, d: MODELS[int(tasks[i] == "complex")],
        "scan": lambda i, x, d: d.selected,
    }
    cand_lengths = [r["length"] for r in test]
    tasks = [r["task"] for r in test]
    if p is not None:
        rules["matched"] = lambda i, x, d: MODELS[int(coins[i] < p)]
    for n in range(11):
        rules[f"frontier_{n}"] = lambda i, x, d, n=n: MODELS[int(coins[i] < n / 10)]
    choices = {name: plan(inputs, rule) for name, rule in rules.items()}
    dump(out / "decisions.json", choices)
    scores = {name: score(test, picks) for name, picks in choices.items()}
    dump(
        out / "by_task.json",
        {
            task: {
                name: score(
                    [r for r in test if r["task"] == task],
                    [m for r, m in zip(test, picks, strict=True) if r["task"] == task],
                )
                for name, picks in choices.items()
            }
            for task in set(tasks)
        },
    )
    times = []
    for i in range(11000):
        x, c = inputs[i % len(inputs)]
        start = perf_counter_ns()
        select(POLICY, x, c)
        elapsed = perf_counter_ns() - start
        if i >= 1000:
            times.append(elapsed)
    with (out / "timing.csv").open("w") as f:
        writer = csv.writer(f)
        writer.writerow(["sample", "selection_ns"])
        writer.writerows(enumerate(times))
    times.sort()
    files = [
        Path(__file__),
        Path("src/ai_gateway/routing.py"),
        Path("src/ai_gateway/profiling.py"),
        out / "matrix.json",
        out / "decisions.json",
    ]
    report = {
        "seed": SEED,
        "type": "simulated workload, measured local selection only",
        "policy": asdict(POLICY),
        "platform": platform.platform(),
        "arch": platform.machine(),
        "python": sys.version,
        "sha256": {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in files},
        "dev_costs": costs,
        "dev_target": target,
        "large_probability": p,
        "selection_us": {f"p{q}": times[q * 100 - 1] / 1000 for q in (50, 95, 99)},
        "test": scores,
    }
    dump(out / "summary.json", report)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args().out)
