"""Export only reviewed aggregates, never raw prompts or predictor coefficients."""

import argparse
import json
import math
from pathlib import Path
from statistics import median

from benchmarks.predictive import predict, vector


def rows(path):
    with path.open() as f:
        next(f)
        yield from map(json.loads, f)


def tail(values):
    return round(sorted(values)[math.ceil(0.95 * len(values)) - 1], 3)


def batches(path):
    groups = {}
    for row in rows(path):
        key = f"{int(row['stream'])}/{row['width']}/{row['arm']}"
        group = groups.setdefault(key, [0, 0, 0, []])
        good = [t for code, t in row["samples"] if code == "200"]
        group[0] += len(row["samples"])
        group[1] += len(good)
        group[2] += sum(code == "503" for code, _ in row["samples"])
        group[3].append(tail(good))
    for group in groups.values():
        if len(group[3]) != 5:
            raise ValueError("Expected five bursts")
        group[3] = median(group[3])
    return groups


def sustained(path):
    samples = {}
    for row in rows(path):
        if isinstance(row, list):
            t, i, arm, status, _, ms = row
            if i >= 0:
                if status != "200" or (t, i, arm) in samples:
                    raise ValueError("Unexpected sustained outcome")
                samples[t, i, arm] = ms
    out = []
    for t in range(5):
        direct, gateway = (
            [samples[t, i, k] for i in range(12000)] for k in ("direct", "gateway")
        )
        out.append(
            [
                tail(direct),
                tail(gateway),
                tail([g - d for d, g in zip(direct, gateway, strict=True)]),
            ]
        )
    return out


def build(raw, policy):
    def figure(name):
        return json.loads(Path("research/figures", name + ".json").read_text())

    pilot = figure("predictive")
    import hashlib

    if hashlib.sha256(policy.read_bytes()).hexdigest() != pilot["artifact_sha256"]:
        raise ValueError("Wrong policy")
    models = json.loads(policy.read_bytes())["models"]
    examples = []
    for prompt in (
        "Classify the sentiment. Reply with only positive or negative.\nText: A delightful little film.",
        "Compute 321 + 174. Reply with only the integer.",
        "A train carries 17 people. At the next stop, 9 leave and 5 board. How many remain?\nShow your work. End with #### followed by the numeric answer.",
    ):
        x = vector(prompt)
        examples.append(
            {
                "text": prompt,
                "features": [round(n, 3) for n in x[1:]],
                "scores": [
                    [round(predict(models[k], x, c), 6) for c in (False, True)]
                    for k in ("small", "large")
                ],
            }
        )
    data = {
        "examples": examples,
        "scores": pilot["scores"],
        "tasks": pilot["tasks"],
        "trials": sustained(raw / "sustained-001.jsonl"),
        "burst": batches(raw / "burst-001.jsonl"),
        "queue": batches(raw / "queue-001.jsonl"),
    }
    for name in ("small", "large"):
        data[name] = [
            [
                c["workers"],
                c["cap"],
                c["median"]["tokens_per_second"],
                c["median"]["p95_ttft_ms"],
            ]
            for c in figure("capacity")["models"][name]["conditions"]
        ]
        data[name + "Slots"] = {
            s: [
                [r["workers"], r["median_tps"], r["median_p95_ms"]]
                for r in obs["observations"]
            ]
            for s, obs in figure("queue-comparison")["models"][name].items()
        }
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    parser.add_argument("policy", type=Path)
    parser.add_argument("--reviewed-archive", type=Path)
    args = parser.parse_args()
    evidence = build(args.raw, args.policy)
    if args.reviewed_archive:
        from benchmarks.review_gpu import review

        evidence["followUp"] = review(args.reviewed_archive, args.policy.parent)
    Path("portfolio/data.js").write_text(
        "const evidence = " + json.dumps(evidence, indent=2, allow_nan=False) + ";\n"
    )
