"""Seed a public synthetic pilot and join two sequential profile exports by identity."""

import argparse
import json
import random
from pathlib import Path


def generate():
    rng = random.Random(1729)
    for i in range(200):
        a, b = rng.sample(range(1, 1000), 2)
        if i % 2:
            template = "addition"
            prompt = f"Compute {a} + {b}. Reply with only the integer."
            gold = str(a + b)
        else:
            template = "comparison"
            prompt = f"Is {a} greater than {b}? Reply with only yes or no."
            gold = "yes" if a > b else "no"
        yield {
            "id": f"{template}-{i:03d}",
            "task": "synthetic",
            "template": template,
            "split": "pilot",
            "prompt": prompt,
            "gold": gold,
        }


def index(rows):
    items = {}
    signatures = set()
    for row in rows:
        key = row["case_id"]
        if key in items:
            raise ValueError("duplicate case ID")
        items[key] = row
        signatures.add(
            tuple(
                row[k]
                for k in (
                    "model",
                    "revision",
                    "tokenizer",
                    "serving",
                    "manifest_sha256",
                    "temperature",
                    "max_tokens",
                    "seed",
                    "evaluator",
                )
            )
        )
    if len(signatures) != 1:
        raise ValueError("empty or mixed run")
    return items


def pair(left, right):
    a, b = index(left), index(right)
    first = next(iter(a.values()))
    second = next(iter(b.values()))
    for k in ("manifest_sha256", "temperature", "max_tokens", "seed", "evaluator"):
        if first[k] != second[k]:
            raise ValueError("incompatible workload or decoding")
    for key in sorted(a.keys() | b.keys()):
        x, y = a.get(key), b.get(key)
        if x and y and any(x[k] != y[k] for k in ("task", "split", "prompt_sha256")):
            raise ValueError("inconsistent paired case")
        yield {"case_id": key, "left": x, "right": y, "paired": bool(x and y)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pair", type=Path, nargs=2)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.pair:
        runs = [
            [json.loads(line) for line in path.read_text().splitlines()]
            for path in args.pair
        ]
        rows = list(pair(*runs))
    else:
        rows = list(generate())
    with args.out.open("x") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")
    print(
        "rows", len(rows), "unpaired", sum(row.get("paired") is False for row in rows)
    )


if __name__ == "__main__":
    main()
