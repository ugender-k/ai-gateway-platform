"""Offline, prompt-only logistic routing. No model calls or live dispatch."""

import argparse
import hashlib
import json
import math
import random
import re
import zipfile
from pathlib import Path
from statistics import fmean

from benchmarks.adaptive import PRICES, SEED, load, paired_interval, partition, score
from benchmarks.analyze import TASKS, require

VERSION = "prompt-logit-v1"
FLOORS = (0.80, 0.85, 0.90, 0.95)
MARGIN = 0.02


def vector(text):
    """Bounded structural features. Never use IDs, declared tasks or gold labels."""
    return (
        1.0,
        min(math.log1p(len(text)) / 8, 1),
        min(len(text.split()) / 80, 1),
        min(len(re.findall(r"\d+", text)) / 8, 1),
        min(sum(text.count(c) for c in "+-*/=><") / 4, 1),
        float("?" in text),
        float("\n" in text),
        float("only" in text.lower().split()),
        float(bool(re.search(r"\b(?:or|either)\b", text, re.IGNORECASE))),
    )


def dot(weights, x):
    return sum(a * b for a, b in zip(weights, x, strict=True))


def sigmoid(value):
    return 1 / (1 + math.exp(-max(-40, min(40, value))))


def logistic(xs, ys):
    """Batch gradient descent on mean log loss plus L2 excluding the intercept."""
    require(bool(xs) and len(xs) == len(ys), "empty or mismatched training data")
    weights = [0.0] * len(xs[0])
    columns = list(zip(*xs, strict=True))
    for _ in range(400):
        errors = [sigmoid(dot(weights, x)) - y for x, y in zip(xs, ys, strict=True)]
        for j, col in enumerate(columns):
            grad = dot(errors, col) / len(ys)
            weights[j] -= 0.35 * (grad + (0.005 * weights[j] if j else 0))
    return weights


def split(records):
    profile, evaluation = partition(records)
    train, cal, dev = [], [], []
    for task in sorted(TASKS):
        group = [r for r in profile if r[0].task == task]
        k = len(group) // 6
        require(k > 0, "insufficient task coverage")
        train.extend(group[: 4 * k])
        cal.extend(group[4 * k : 5 * k])
        dev.extend(group[5 * k :])
    return train, cal, dev, evaluation


def fit(train, cal, features):
    result = {}
    for name in PRICES:
        weights = logistic(
            [features[f.digest] for f, _ in train],
            [o[name].normalized for _, o in train],
        )
        logits = [(1.0, dot(weights, features[f.digest])) for f, _ in cal]
        labels = [o[name].normalized for _, o in cal]
        scaling = logistic(logits, labels)
        require(
            len(set(labels)) == 2 and scaling[1] > 0, "insufficient calibration signal"
        )
        result[name] = {"weights": weights, "scaling": scaling}
    return result


def predict(model, x, calibrated=True):
    logit = dot(model["weights"], x)
    return sigmoid(dot(model["scaling"], (1.0, logit)) if calibrated else logit)


def route(prob, floor, allowed=("small", "large")):
    if (
        floor is not None
        and "small" in allowed
        and prob["small"] >= floor
        and prob["large"] - prob["small"] <= MARGIN
    ):
        return "small"
    return "large" if "large" in allowed else None


def probabilities(models, x):
    return {name: predict(model, x) for name, model in models.items()}


def choose_floor(dev, models, features):
    estimates = [probabilities(models, features[f.digest]) for f, _ in dev]
    labels = [o for _, o in dev]
    candidates = []
    for floor in FLOORS:
        choices = [route(p, floor) for p in estimates]
        delta = sum(
            o[k].normalized - o["large"].normalized
            for k, o in zip(choices, labels, strict=True)
        )
        if delta >= -len(dev) * MARGIN and choices.count("small") > 0:
            candidates.append((choices.count("small"), floor))
    return max(candidates)[1] if candidates else None


def calibration(probs, labels):
    pairs = list(zip(probs, labels, strict=True))
    require(bool(pairs) and all(0 <= p <= 1 for p, _ in pairs), "invalid probabilities")
    bins = []
    error = 0.0
    for i in range(10):
        group = [(p, y) for p, y in pairs if min(int(p * 10), 9) == i]
        if group:
            predicted = fmean(p for p, _ in group)
            observed = fmean(y for _, y in group)
            error += len(group) * abs(predicted - observed)
            bins.append(
                {
                    "lower": i / 10,
                    "count": len(group),
                    "mean": round(predicted, 5),
                    "observed": round(observed, 5),
                }
            )
    return {
        "brier": round(fmean((p - y) ** 2 for p, y in pairs), 5),
        "ece": round(error / len(pairs), 5),
        "bins": bins,
    }


def evaluate(records, features):
    train, cal, dev, evaluation = split(records)
    models = fit(train, cal, features)
    floor = choose_floor(dev, models, features)
    report = measure(evaluation, features, models, floor)
    report["splits"] = [len(x) for x in (train, cal, dev, evaluation)]
    return report, models


def frozen_replay(records, features, artifact):
    require(
        artifact["version"] == VERSION
        and artifact["margin"] == MARGIN
        and artifact["floor"] in (*FLOORS, None),
        "unsupported policy",
    )
    require(
        set(artifact["excluded"]).isdisjoint(f.digest for f, _ in records),
        "pilot prompt reused",
    )
    for name in PRICES:
        model = artifact["models"][name]
        require(
            len(model["weights"]) == len(vector(""))
            and len(model["scaling"]) == 2
            and model["scaling"][1] > 0
            and all(math.isfinite(w) for w in model["weights"] + model["scaling"]),
            "invalid coefficients",
        )
    return measure(records, features, artifact["models"], artifact["floor"])


def measure(evaluation, features, models, floor):
    inputs = [features[f.digest] for f, _ in evaluation]
    choices = [route(probabilities(models, x), floor) for x in inputs]
    indices = set(
        random.Random(SEED).sample(range(len(inputs)), choices.count("small"))
    )
    plans = {
        "predictive": choices,
        "large": ["large"] * len(inputs),
        "matched": ["small" if i in indices else "large" for i in range(len(inputs))],
    }
    labels = [o for _, o in evaluation]
    scores = {}
    for name, plan in plans.items():
        scores[name] = {
            **score(plan, labels),
            "paired_95_pp": paired_interval(evaluation, plan),
        }
    diagnostics = {}
    for name, model in models.items():
        diagnostics[name] = {
            mode: calibration(
                [predict(model, x, mode == "scaled") for x in inputs],
                [o[name].normalized for o in labels],
            )
            for mode in ("raw", "scaled")
        }
    tasks = {}
    for task in sorted(TASKS):
        subset = [
            (k, o)
            for k, (f, o) in zip(choices, evaluation, strict=True)
            if f.task == task
        ]
        tasks[task] = {
            "n": len(subset),
            "small": sum(k == "small" for k, _ in subset),
            "correct": sum(o[k].normalized for k, o in subset),
            "reference": sum(o["large"].normalized for _, o in subset),
        }
    return {
        "version": VERSION,
        "evaluation_n": len(evaluation),
        "floor": floor,
        "margin": MARGIN,
        "scores": scores,
        "tasks": tasks,
        "calibration": diagnostics,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("manifest", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--frozen", type=Path)
    mode.add_argument(
        "--freeze",
        type=Path,
        help="New private model file for later independent replay",
    )
    args = parser.parse_args()
    records, sha = load(args.archive, args.manifest)
    texts = [
        json.loads(line)["prompt"] for line in args.manifest.read_bytes().splitlines()
    ]
    features = {
        hashlib.sha256(text.encode()).hexdigest(): vector(text) for text in texts
    }
    with zipfile.ZipFile(args.archive) as archive:
        profiles = {}
        for size in PRICES:
            meta = json.loads(archive.read(size + "-load.json"))["meta"]
            profiles[size] = {
                k: meta[k]
                for k in (
                    "model",
                    "revision",
                    "tokenizer",
                    "serving",
                    "temperature",
                    "seed",
                    "evaluator",
                )
            }
    if args.frozen:
        payload = args.frozen.read_bytes()
        artifact = json.loads(payload)
        require(artifact["source_sha256"] != sha, "training archive reused")
        require(artifact["profiles"] == profiles, "model or serving profile changed")
        report = frozen_replay(records, features, artifact)
    else:
        report, models = evaluate(records, features)
        artifact = {
            "version": VERSION,
            "models": models,
            "floor": report["floor"],
            "margin": MARGIN,
            "source_sha256": sha,
            "excluded": sorted(features),
            "profiles": profiles,
        }
        payload = json.dumps(artifact, sort_keys=True).encode()
        if args.freeze:
            with args.freeze.open("xb") as out:
                out.write(payload)
    print(
        json.dumps(
            {
                "archive_sha256": sha,
                "artifact_sha256": hashlib.sha256(payload).hexdigest(),
                **report,
            },
            indent=2,
        )
    )
