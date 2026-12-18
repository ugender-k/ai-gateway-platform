"""Validate private GPU evidence and print an aggregate-only review."""

import argparse
import hashlib
import json
import math
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

from benchmarks.adaptive import Features, Outcome
from benchmarks.analyze import require
from benchmarks.predictive import frozen_replay, vector

POLICY = "d0a3131351a6a6383f445f9f0c257206a99743c33b9b395243ed00400f98c848"
MANIFEST = "d5e20f5cc025c9979eb8fef35380f9248fb80cfc895e4d9b6f96ba54fe538e12"
SIZES = ("small", "large")
NAMES = {"routing.json"} | {
    s + suffix for s in SIZES for suffix in (".jsonl", "-latency.json", "-agent.json")
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load_archive(path):
    with ZipFile(path) as z:
        require(
            len(z.infolist()) == 7
            and set(z.namelist()) == NAMES
            and sum(i.file_size for i in z.infolist()) < 16_000_000,
            "unexpected archive",
        )
        return {
            name: list(map(json.loads, z.read(name).splitlines()))
            if name.endswith(".jsonl")
            else json.loads(z.read(name))
            for name in NAMES
        }


def agent(data, model):
    rows = data["results"]
    require(
        data["source"] == "vllm"
        and data["model"] == model
        and data["suite"] == "issue-selection-v1"
        and len(rows) == 8,
        "agent profile",
    )
    counts = Counter()
    for i, row in enumerate(rows, 1):
        outcome = row["outcome"]
        group = "lookup" if i <= 6 else "denial"
        require(
            row["case"] == i
            and outcome in ("completed", "denied", "gateway_error", "invalid")
            and type(row["passed"]) is bool
            and row["reads"] == int(outcome == "completed"),
            "agent outcome",
        )
        require(
            not row["passed"] or outcome == ("completed" if i <= 6 else "denied"),
            "agent credit",
        )
        counts[group + "_total"] += 1
        counts[group + "_passed"] += row["passed"]
        counts[outcome] += 1
    require(dict(counts) == data["counts"], "agent counts")
    return dict(counts)


def p95(values):
    return (
        round(sorted(values)[math.ceil(0.95 * len(values)) - 1], 3) if values else None
    )


def valid_time(x):
    return type(x) in (int, float) and math.isfinite(x) and x >= 0


def timing(rows):
    pairs = {}
    for r in rows:
        key = r["stream"], r["pair"], r["arm"]
        require(
            type(key[0]) is bool
            and type(key[1]) is int
            and 0 <= key[1] < 20
            and key[2] in ("direct", "gateway")
            and key not in pairs,
            "timing pair",
        )
        require(valid_time(r["elapsed_ms"]) and r["elapsed_ms"] > 0, "elapsed")
        if "error" not in r:
            if key[0]:
                require(
                    valid_time(r["first_ms"])
                    and r["first_ms"] <= r["elapsed_ms"]
                    and all(map(valid_time, r["content_gaps_ms"])),
                    "stream timing",
                )
            else:
                require(
                    type(r["tokens"]) is int and 0 < r["tokens"] <= 64, "output tokens"
                )
        pairs[key] = r
    require(len(pairs) == 80, "missing timings")
    report = {}
    for stream in (False, True):
        section = {}
        for arm in ("direct", "gateway"):
            good = [
                r
                for (s, _, a), r in pairs.items()
                if s == stream and a == arm and "error" not in r
            ]
            stats = {
                "failed": 20 - len(good),
                "elapsed_p95_ms": p95([r["elapsed_ms"] for r in good]),
            }
            if stream:
                stats.update(
                    first_content_p95_ms=p95([r["first_ms"] for r in good]),
                    gap_p95_ms=p95([v for r in good for v in r["content_gaps_ms"]]),
                )
            elif good:
                stats["serial_tokens_s"] = round(
                    1000
                    * sum(r["tokens"] for r in good)
                    / sum(r["elapsed_ms"] for r in good),
                    2,
                )
            section[arm] = stats
        deltas = []
        for i in range(20):
            d, g = (pairs[stream, i, a] for a in ("direct", "gateway"))
            if "error" not in d and "error" not in g:
                deltas.append(g["elapsed_ms"] - d["elapsed_ms"])
        section.update(valid_pairs=len(deltas), paired_delta_p95_ms=p95(deltas))
        report["stream" if stream else "buffered"] = section
    return report


def review(path, kit):
    data = load_archive(path)
    raw = (kit / "cases.jsonl").read_bytes()
    policy = (kit / "policy.json").read_bytes()
    require(sha(raw) == MANIFEST and sha(policy) == POLICY, "private inputs changed")
    frozen = json.loads(policy)
    supplied = data["routing.json"]
    require(
        supplied["profiles"] == frozen["profiles"]
        and supplied["policy_sha256"] == POLICY
        and supplied["manifest_sha256"] == MANIFEST,
        "profile mismatch",
    )
    result = {"archive_sha256": sha(path.read_bytes())}
    for size in SIZES:
        require(len(data[size + ".jsonl"]) == 600, "missing cases")
        result[size] = {
            "agent": agent(
                data[size + "-agent.json"], frozen["profiles"][size]["model"]
            ),
            "timing": timing(data[size + "-latency.json"]),
        }
    for mode in ("expanded-v1", "numeric-v2"):
        records = []
        features = {}
        for i, c in enumerate(map(json.loads, raw.splitlines())):
            h = sha(c["prompt"].encode())
            features[h] = vector(c["prompt"])
            outcomes = {}
            for size in SIZES:
                r = data[size + ".jsonl"][i]
                require(
                    r["case_id"] == c["id"]
                    and r["prompt_sha256"] == h
                    and r["template"] == c["template"]
                    and r["task"] == c["task"]
                    and "error" not in r,
                    "case identity",
                )
                require(
                    r["max_tokens"] == 512
                    and type(r["completion_tokens"]) is int
                    and 0 < r["completion_tokens"] <= 512
                    and valid_time(r["latency_ms"])
                    and valid_time(r["ttft_ms"])
                    and r["ttft_ms"] <= r["latency_ms"],
                    "case metrics",
                )
                require(
                    r["finish"] in ("length", "stop")
                    and type(r["normalized"]) is bool
                    and type(r["correct"]) is bool
                    and (
                        r["finish"] == "stop" or not (r["normalized"] or r["correct"])
                    ),
                    "case score",
                )
                ok = r["normalized"]
                if mode == "numeric-v2" and c["task"] == "gsm8k":
                    require(
                        r["candidate"] in ("match", "wrong", "truncated", "unparsed")
                        and (r["candidate"] == "truncated")
                        == (r["finish"] == "length"),
                        "math grade",
                    )
                    ok = r["candidate"] == "match"
                outcomes[size] = Outcome(
                    r["correct"], ok, True, r["completion_tokens"], r["latency_ms"]
                )
            records.append((Features(h, c["template"], len(c["prompt"])), outcomes))
        recomputed = frozen_replay(records, features, frozen)
        require(recomputed == supplied[mode], "replay mismatch")
        result[mode] = recomputed["scores"]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument(
        "--kit",
        type=Path,
        required=True,
        help="Directory containing the matching evaluation kit",
    )
    args = parser.parse_args()
    print(json.dumps(review(args.archive, args.kit), indent=2, allow_nan=False))
