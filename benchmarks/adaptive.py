"""Exploratory offline policy replay. Never reads provider keys or dispatches calls."""

import argparse
import hashlib
import json
import math
import random
import zipfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from ai_gateway.profiling import wilson_lower
from benchmarks.analyze import TASKS, analyze, require

SEED = 1729
PRICES = {"small": 1, "large": 2}


@dataclass(frozen=True)
class Features:
    digest: str
    task: str
    chars: int


@dataclass(frozen=True)
class Outcome:
    strict: bool
    normalized: bool
    valid: bool
    tokens: int
    latency_ms: float


@dataclass(frozen=True)
class Limits:
    quality: float = 0.75
    reliability: float = 0.90
    latency_ms: float = 10000
    min_samples: int = 59
    budget: int = 2


def load(archive, manifest):
    provenance = analyze(archive)
    raw = manifest.read_bytes()
    require(
        hashlib.sha256(raw).hexdigest() == provenance["manifest_sha256"],
        "manifest mismatch",
    )
    with zipfile.ZipFile(archive) as z:
        rows = {
            k: list(map(json.loads, z.read(k + ".jsonl").splitlines())) for k in PRICES
        }
    records = []
    for i, case in enumerate(map(json.loads, raw.splitlines())):
        text = case["prompt"]
        digest = hashlib.sha256(text.encode()).hexdigest()
        features = Features(digest, case["template"], len(text))
        outcomes = {}
        for k in PRICES:
            r = rows[k][i]
            require(
                r["case_id"] == case["id"]
                and r["prompt_sha256"] == digest
                and features.task == r["template"],
                "case mismatch",
            )
            outcomes[k] = Outcome(
                r["correct"],
                r["normalized"],
                "error" not in r,
                r.get("completion_tokens", 0),
                r["latency_ms"],
            )
        records.append((features, outcomes))
    require(
        len(records) == len({f.digest for f, _ in records}) == sum(TASKS.values()),
        "missing or repeated prompt",
    )
    return records, provenance["archive_sha256"]


def partition(records):
    profile = []
    evaluation = []
    for task in sorted(TASKS):
        group = sorted(
            (r for r in records if r[0].task == task), key=lambda r: r[0].digest
        )
        n = len(group) * 3 // 5
        profile.extend(group[:n])
        evaluation.extend(group[n:])
    return profile, evaluation


def eligible(samples, limits):
    valid = [s for s in samples if s.valid]
    return bool(
        valid
        and len(samples) >= limits.min_samples
        and wilson_lower(sum(s.normalized for s in valid), len(valid)) >= limits.quality
        and wilson_lower(len(valid), len(samples)) >= limits.reliability
        and max(s.latency_ms for s in samples) <= limits.latency_ms
    )


def fit(profile, limits):
    # Learn the longest short-prompt cutoff within a 2 pp empirical margin.
    delta = 0
    cutoff = 0
    by_length = Counter()
    for f, out in profile:
        by_length[f.chars] += int(out["small"].normalized) - int(
            out["large"].normalized
        )
    for length in sorted(by_length):
        delta += by_length[length]
        if delta * 100 >= -2 * len(profile):
            cutoff = length
    routes = {}
    for task in TASKS:
        allowed = [
            k
            for k in PRICES
            if PRICES[k] <= limits.budget
            and eligible([o[k] for f, o in profile if f.task == task], limits)
        ]
        routes[task] = min(allowed, key=PRICES.get, default=None)
    return cutoff, routes


def decide(features, cutoff, routes):
    # No evaluation outcomes enter these decisions.
    order = list(range(len(features)))
    random.Random(SEED).shuffle(order)
    constrained = [routes.get(f.task) for f in features]
    plans = {
        "large": ["large"] * len(features),
        "small": ["small"] * len(features),
        "task": ["small" if f.task == "sst2" else "large" for f in features],
        "length": ["small" if f.chars <= cutoff else "large" for f in features],
        "constrained": constrained,
    }
    for name, n in (
        ("uniform", len(features) // 2),
        ("matched", constrained.count("small")),
    ):
        indices = (
            order
            if name == "uniform"
            else [i for i in order if constrained[i] is not None]
        )
        cheap = set(indices[:n])
        plans[name] = [
            None
            if name == "matched" and constrained[i] is None
            else "small"
            if i in cheap
            else "large"
            for i in range(len(features))
        ]
    return plans


def score(choices, labels):
    pairs = list(zip(choices, labels, strict=True))
    selected = [o[k] for k, o in pairs if k]
    delta = sum(s.normalized for s in selected) - sum(
        o["large"].normalized for o in labels
    )
    latency = sorted(s.latency_ms for s in selected if s.valid)
    return {
        "admitted": len(selected),
        "valid": len(latency),
        "small": choices.count("small"),
        "strict": sum(s.strict for s in selected),
        "normalized": sum(s.normalized for s in selected),
        "delta_pp": round(100 * delta / len(labels), 3),
        "tokens": sum(s.tokens for s in selected),
        "p95_ms": round(latency[math.ceil(0.95 * len(latency)) - 1], 2)
        if latency
        else None,
        "simulated_units": sum(PRICES[k] for k in choices if k),
    }


def paired_interval(evaluation, choices):
    """Descriptive percentile interval, resampling within each task."""
    groups = {task: [] for task in TASKS}
    for (features, outcomes), k in zip(evaluation, choices, strict=True):
        chosen = bool(k and outcomes[k].normalized)
        groups[features.task].append(int(chosen) - int(outcomes["large"].normalized))
    rng = random.Random(SEED)
    draws = sorted(
        sum(sum(rng.choices(group, k=len(group))) for group in groups.values() if group)
        for _ in range(5000)
    )
    return [round(100 * draws[i] / len(evaluation), 3) for i in (124, 4874)]


DEFAULT_LIMITS = Limits()


def replay(records, limits=DEFAULT_LIMITS):
    profile, evaluation = partition(records)
    cutoff, routes = fit(profile, limits)
    plans = decide([f for f, _ in evaluation], cutoff, routes)
    labels = [o for _, o in evaluation]
    plans["oracle"] = [
        min(PRICES, key=lambda k: (not o[k].normalized, PRICES[k])) for o in labels
    ]
    scores = {name: score(plan, labels) for name, plan in plans.items()}
    for name, plan in plans.items():
        scores[name]["paired_95_pp"] = paired_interval(evaluation, plan)
    return {
        "profile_n": len(profile),
        "evaluation_n": len(labels),
        "cutoff_chars": cutoff,
        "routes": routes,
        "scores": scores,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    records, sha = load(args.archive, args.manifest)
    print(json.dumps({"archive_sha256": sha, **replay(records)}, indent=2))
