#!/usr/bin/env bash
# Standalone client. Keep this beside vllm-vm.sh on the GPU VM.
set -euo pipefail
umask 077
if [[ $EUID == 0 && -n "${SUDO_USER:-}" && "$SUDO_USER" != root ]]; then
  echo "Run bash vllm-benchmark.sh as your normal user. The launcher handles Docker sudo." >&2
  exit 1
fi
# Keep PWD unchanged: the launcher reads the VM key here, and results belong to this user.
here="$(cd "$(dirname "$0")" && pwd)"
case "${1:-}" in
  prepare|compare) ;;
  small|large|diagnose-small|diagnose-large|capture-small|validate-small|validate-large)
    exports="$(bash "$here/vllm-vm.sh" env)"
    eval "$exports"
    : "${MODEL:?}" "${PROFILE_API_KEY:?}" "${PORT:?}" "${REVISION:?}" "${TOKENIZER:?}" "${SERVING:?}"
    ;;
  *) echo "Usage: bash vllm-benchmark.sh prepare|small|large|compare|diagnose-small|diagnose-large|capture-small|validate-small|validate-large [directory]" >&2; exit 2 ;;
esac
python3 - "$1" "${2:-vm-benchmark}" <<'PY'
import hashlib
import http.client
import json
import math
import os
import random
import re
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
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


def digest(data):
    return hashlib.sha256(data).hexdigest()


def prepare(root):
    if root.exists():
        raise SystemExit(
            "Directory exists. Reuse it for runs or choose a new directory."
        )
    sources = []

    def fetch(url):
        for attempt in range(3):
            try:
                with urllib.request.urlopen(url, timeout=45) as response:
                    data = response.read()
                    sources.append(
                        {
                            "url": url,
                            "revision": response.headers.get("X-Revision"),
                            "sha256": digest(data),
                        }
                    )
                    return data
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(2)

    rng = random.Random(1729)
    cases = list(generate())
    mathrows = fetch(
        "https://raw.githubusercontent.com/openai/grade-school-math/master/grade_school_math/data/train.jsonl"
    ).splitlines()
    for i in rng.sample(range(len(mathrows)), 200):
        row = json.loads(mathrows[i])
        gold = row["answer"].split("#### ")[-1].strip().replace(",", "")
        Decimal(gold)
        cases.append(
            {
                "id": f"gsm8k-train-{i}",
                "task": "gsm8k",
                "template": "gsm8k",
                "split": "pilot",
                "prompt": row["question"]
                + "\nShow your work. End with #### followed by the numeric answer.",
                "gold": gold,
            }
        )
    labels = ["negative", "positive"]
    buckets = [[], []]
    seen = set()
    for offset in range(0, 400, 100):
        page = json.loads(
            fetch(
                f"https://datasets-server.huggingface.co/rows?dataset=nyu-mll%2Fglue&config=sst2&split=train&offset={offset}&length=100"
            )
        )
        if (
            next(f for f in page["features"] if f["name"] == "label")["type"]["names"]
            != labels
            or len(page["rows"]) != 100
        ):
            raise ValueError("Invalid SST-2 page")
        for i, item in enumerate(page["rows"], offset):
            r = item["row"]
            if (
                item["truncated_cells"]
                or item["row_idx"] != i
                or r["label"] not in (0, 1)
            ):
                raise ValueError("Invalid SST-2 row")
            sentence = r["sentence"].strip()
            if sentence and sentence not in seen:
                seen.add(sentence)
                buckets[r["label"]].append(
                    {
                        "id": f"sst2-train-{r['idx']}",
                        "task": "sst2",
                        "template": "sst2",
                        "split": "pilot",
                        "prompt": f"Classify the sentiment. Reply with only positive or negative.\nText: {sentence}",
                        "gold": labels[r["label"]],
                    }
                )
    if len({s["revision"] for s in sources[1:]}) != 1:
        raise ValueError("SST-2 changed during download")
    for bucket in buckets:
        cases.extend(rng.sample(bucket, 100))
    rng.shuffle(cases)
    if len({c["id"] for c in cases}) != 600:
        raise ValueError("Duplicate IDs")
    payload = b"".join((json.dumps(c) + "\n").encode() for c in cases)
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    (root / "cases.jsonl").write_bytes(payload)
    (root / "manifest.json").write_text(
        json.dumps(
            {"sources": sources, "manifest_sha256": digest(payload), "seed": 1729},
            indent=2,
        )
    )
    print("Frozen 600 cases", digest(payload))


def grade(case, text):
    text = text.strip()
    gold = case["gold"]
    if case["task"] == "gsm8k":
        match = re.search(
            r"(?:^|\n)####\s*([-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)$", text
        )
        ok = bool(match and Decimal(match[1].replace(",", "")) == Decimal(gold))
        return ok, ok
    normalized = (
        re.sub(r"[.!?]$", "", text.lower())
        if case["template"] in ("comparison", "sst2")
        else text
    )
    return text == gold, normalized == gold


def read_stream(response, start):
    parts = []
    first = finish = tokens = None
    for line in response:
        if not line.startswith(b"data:"):
            continue
        data = line[5:].strip()
        if data == b"[DONE]":
            break
        obj = json.loads(data)
        if "error" in obj or obj["model"] != os.environ["MODEL"]:
            raise ValueError("stream")
        if obj.get("usage"):
            tokens = obj["usage"]["completion_tokens"]
        for choice in obj["choices"]:
            content = choice["delta"].get("content")
            if content:
                if first is None:
                    first = time.perf_counter() - start
                parts.append(content)
            finish = choice.get("finish_reason") or finish
    else:
        raise EOFError
    if (
        first is None
        or finish not in ("stop", "length")
        or type(tokens) != int
        or tokens <= 0
    ):
        raise ValueError("incomplete")
    return "".join(parts), {
        "ttft_ms": first * 1000,
        "finish": finish,
        "completion_tokens": tokens,
    }


def request(case, diagnostic=False, capture=False, numeric=False):
    env = os.environ
    cap = 512
    row = {
        "case_id": case["id"],
        "task": case["task"],
        "template": case["template"],
        "prompt_sha256": digest(case["prompt"].encode()),
        "max_tokens": cap,
        "correct": False,
        "normalized": False,
    }
    conn = http.client.HTTPConnection("127.0.0.1", int(env["PORT"]), timeout=120)
    start = time.perf_counter()
    try:
        payload = {
            "model": env["MODEL"],
            "messages": [{"role": "user", "content": case["prompt"]}],
            "temperature": 0,
            "seed": 1729,
            "max_tokens": cap,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        conn.request(
            "POST",
            "/v1/chat/completions",
            json.dumps(payload),
            {
                "Content-Type": "application/json",
                "Authorization": "Bearer " + env["PROFILE_API_KEY"],
            },
        )
        response = conn.getresponse()
        if response.status != 200:
            row["error"] = f"http_{response.status}"
        else:
            text, metrics = read_stream(response, start)
            row.update(metrics)
            if capture:
                rtext = text.strip()
                row["tail"] = rtext[-400:]
                row["tail_clipped"] = len(rtext) > 400
            if capture or numeric:
                value = extract_numeric(text) if row["finish"] == "stop" else None
                row["parsed_number"] = str(value) if value is not None else None
                row["candidate"] = (
                    "truncated"
                    if row["finish"] == "length"
                    else "unparsed"
                    if value is None
                    else "match"
                    if value == Decimal(case["gold"])
                    else "wrong"
                )
            if diagnostic:
                row["diagnosis"] = (
                    "truncated"
                    if row["finish"] == "length"
                    else diagnostic_label(case, text)
                )
            if case["task"] != "load" and row["finish"] == "stop":
                row["correct"], row["normalized"] = grade(case, text)
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        EOFError,
        http.client.HTTPException,
    ) as exc:
        row["error"] = type(exc).__name__
    finally:
        row["latency_ms"] = (time.perf_counter() - start) * 1000
        conn.close()
    return row


def monitor(stop, samples, gpu, start):
    while not stop.is_set():
        try:
            output = subprocess.check_output(
                [
                    "nvidia-smi",
                    "-i",
                    gpu,
                    "--query-gpu=utilization.gpu,memory.used,memory.total",
                    "--format=csv,noheader,nounits",
                ],
                timeout=3,
                stderr=subprocess.DEVNULL,
                text=True,
            )
            util, used, total = [
                int(v) if v.strip().isdigit() else None
                for v in output.strip().split(",")
            ]
            if not stop.is_set():
                samples.append(
                    {
                        "seconds": time.perf_counter() - start,
                        "util_pct": util,
                        "used_mib": used,
                        "total_mib": total,
                    }
                )
        except (OSError, subprocess.SubprocessError, ValueError):
            return
        stop.wait(0.5)


def stats(rows):
    good = [r for r in rows if "error" not in r]
    result = {
        "count": len(rows),
        "failed": len(rows) - len(good),
        "length": sum(r["finish"] == "length" for r in good),
        "output_tokens": sum(r["completion_tokens"] for r in good),
    }
    for key in ("ttft_ms", "latency_ms"):
        values = sorted(r[key] for r in good)
        for p in (50, 95):
            result[f"p{p}_{key}"] = (
                round(values[math.ceil(len(values) * p / 100) - 1], 2)
                if values
                else None
            )
    return result


def load_cases():
    return [
        {
            "id": f"load-{i}",
            "task": "load",
            "template": "long",
            "prompt": f"Write a detailed 600-word tutorial with examples on {topic}.",
        }
        for i, topic in enumerate(
            [
                "binary search",
                "sorting",
                "hash tables",
                "graph traversal",
                "queues",
                "heaps",
                "recursion",
                "dynamic programming",
                "caching",
                "trees",
                "stacks",
                "linked lists",
            ]
        )
    ]


def window(cases, workers, gpu):
    samples = []
    stop = threading.Event()
    start = time.perf_counter()
    thread = threading.Thread(target=monitor, args=(stop, samples, gpu, start))
    thread.start()
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            rows = list(pool.map(request, cases))
    finally:
        elapsed = time.perf_counter() - start
        stop.set()
        thread.join()
    summary = stats(rows)
    utils = [s["util_pct"] for s in samples if s["util_pct"] is not None]
    return dict(
        workers=workers,
        seconds=elapsed,
        tokens_per_second=round(summary["output_tokens"] / elapsed, 2),
        mean_gpu_pct=sum(utils) / len(utils) if utils else None,
        peak_mib=max(
            (s["used_mib"] for s in samples if s["used_mib"] is not None), default=None
        ),
        samples=samples,
        rows=rows,
        **summary,
    )


models = {
    "small": "Qwen/Qwen2.5-1.5B-Instruct-AWQ",
    "large": "Qwen/Qwen2.5-7B-Instruct-AWQ",
}


def run(root, size, cases, sha):
    env = os.environ
    if env["MODEL"] != models[size]:
        raise SystemExit("Wrong active model")
    gpu = env["SERVING"].split(";gpu=")[-1]
    path = root / (size + ".jsonl")
    if path.exists():
        raise SystemExit("Run already exists. Use a fresh directory for a new pair.")
    warm = request(
        {"id": "warm", "task": "load", "template": "warm", "prompt": "Reply with OK."}
    )
    if "error" in warm:
        raise SystemExit("Streaming warmup failed: " + warm["error"])
    meta = {
        "model": env["MODEL"],
        "revision": env["REVISION"],
        "tokenizer": env["TOKENIZER"],
        "serving": env["SERVING"],
        "temperature": 0,
        "seed": 1729,
        "manifest_sha256": sha,
        "evaluator": "expanded-v1",
        "split": "pilot",
    }
    failures = 0
    with path.open("x") as out:
        for i, c in enumerate(cases, 1):
            row = request(c)
            print(json.dumps(dict(**meta, **row)), file=out, flush=True)
            failures = failures + 1 if "error" in row else 0
            if failures >= 5:
                raise SystemExit("Five consecutive errors. Partial evidence retained.")
            if i % 25 == 0:
                print(size, i, "/ 600", flush=True)
    windows = []
    for workers in (1, 2, 4):
        w = window(load_cases(), workers, gpu)
        windows.append(w)
        print(
            size,
            workers,
            "workers",
            w["tokens_per_second"],
            "tokens/s",
            w["failed"],
            "failed",
            flush=True,
        )
    with (root / (size + "-load.json")).open("x") as out:
        json.dump({"meta": meta, "windows": windows}, out)


def compare(root, cases, sha):
    files = ["manifest.json"]
    runs = []
    report = {}
    for size, model in models.items():
        files.extend([size + ".jsonl", size + "-load.json"])
        rows = [
            json.loads(line) for line in (root / files[-2]).read_text().splitlines()
        ]
        load = json.loads((root / files[-1]).read_text())
        meta = load["meta"]
        if (
            len(rows) != 600
            or meta["model"] != model
            or meta["manifest_sha256"] != sha
            or meta["evaluator"] != "expanded-v1"
            or meta["seed"] != 1729
            or meta["temperature"] != 0
        ):
            raise ValueError("Incompatible run")

        def verify(rows, expected):
            if len(rows) != len(expected):
                raise ValueError("Incomplete window")
            for r, c in zip(rows, expected):
                if (
                    r["case_id"] != c["id"]
                    or r["prompt_sha256"] != digest(c["prompt"].encode())
                    or r["max_tokens"] != 512
                    or r["template"] != c["template"]
                ):
                    raise ValueError("Unpaired workload")

        verify(rows, cases)
        if any(r[k] != v for r in rows for k, v in meta.items()):
            raise ValueError("Mixed runs")
        if [w["workers"] for w in load["windows"]] != [1, 2, 4]:
            raise ValueError("Missing load window")
        for w in load["windows"]:
            verify(w["rows"], load_cases())
        runs.append(rows)
        report[size] = {
            "meta": meta,
            "load": [
                {k: v for k, v in w.items() if k not in ("rows", "samples")}
                for w in load["windows"]
            ],
        }
    if runs[0][0]["serving"] != runs[1][0]["serving"]:
        raise ValueError("Serving settings differ")
    report["quality"] = {}
    for template in ("addition", "comparison", "gsm8k", "sst2"):
        a, b = [[r for r in rows if r["template"] == template] for rows in runs]
        group = {}
        for size, rows in zip(models, (a, b)):
            group[size] = dict(
                **stats(rows),
                correct=sum(r["correct"] for r in rows),
                normalized=sum(r["normalized"] for r in rows),
            )
        for metric in ("correct", "normalized"):
            group[metric] = {
                "small_only": sum(x[metric] and not y[metric] for x, y in zip(a, b)),
                "large_only": sum(y[metric] and not x[metric] for x, y in zip(a, b)),
                "both": sum(x[metric] and y[metric] for x, y in zip(a, b)),
            }
        report["quality"][template] = group
        print(
            template,
            group["small"]["correct"],
            group["large"]["correct"],
            "out of",
            len(a),
        )
    summary = json.dumps(report, indent=2)
    (root / "comparison.json").write_text(summary)
    with zipfile.ZipFile(root / "results.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        for name in files + ["comparison.json"]:
            archive.write(root / name, name)
    print(root / "results.zip")


def diagnostic_label(case, text):
    strict, normalized = grade(case, text)
    if strict:
        return "strict_correct"
    if normalized:
        return "format_only"
    if case["template"] != "gsm8k":
        label = re.sub(r"[.!?]$", "", text.strip().lower())
        return (
            "wrong_label"
            if label
            in (
                ("yes", "no")
                if case["template"] == "comparison"
                else ("positive", "negative")
            )
            else "unparsed"
        )
    # Only accept a standalone number, boxed number or explicit final answer.
    last = text.strip().splitlines()[-1].strip() if text.strip() else ""
    match = re.fullmatch(
        r"(?i)(?:(####|(?:the )?(?:final )?answer(?: is|:))\s*)?"
        r"(?P<box>\\boxed\{)?\$?([-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\}?[.!]?",
        last,
    )
    if not match:
        return "unparsed"
    if Decimal(match[3].replace(",", "")) == Decimal(case["gold"]):
        return "alternate_numeric_match"
    return (
        "wrong_canonical_number"
        if match[1] == "####" and re.fullmatch(r"####\s*[-+0-9,.]+", last)
        else "wrong_alternate_number"
    )


def original_meta(root, size, sha):

    load = json.loads((root / (size + "-load.json")).read_text())
    meta = load["meta"]
    if (
        meta["manifest_sha256"] != sha
        or meta["model"] != models[size]
        or any(
            meta[k] != os.environ[k.upper()]
            for k in ("model", "revision", "tokenizer", "serving")
        )
        or meta["seed"] != 1729
        or meta["temperature"] != 0
        or meta["evaluator"] != "expanded-v1"
    ):
        raise SystemExit("Use the original model, settings and manifest")
    return meta


def extract_numeric(text):
    """GSM8K numeric-v2. Extract before consulting any reference value."""
    lines = text.strip().splitlines()
    if not lines:
        return None
    final = lines[-1].strip()
    if final in (r"\]", "$$") and len(lines) > 1:
        final = lines[-2].strip() + final
        if len(lines) > 2 and lines[-3].strip() in (r"\[", "$$"):
            final = lines[-3].strip() + final
    number = r"[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"

    def parse(value):
        return Decimal(value.replace(",", ""))

    final = re.sub(r"\s+", " ", final)
    if re.search(
        r"(?i)\b(?:or|either|approximately)\b|[%=]|\\(?:frac|times)|\d\s*[-+×÷*]\s*\d",
        final,
    ):
        return None
    if re.search(r"(?i)\bbetween\s+\$?\d", final):
        return None
    if re.search(r"(?i)\b(?:final )?answer is ####\s*:", final):
        final = final.rsplit("####", 1)[1].lstrip(": ")
    final = re.sub(r"(?i)^\*\*((?:final )?answer:)\*\*", r"\1", final)
    # Explicit emphasis may disambiguate a conclusion containing context numbers.
    emphasized = re.findall(r"\\boxed\{([^{}]*)\}|\*\*([^*]+)\*\*", final)
    if emphasized:
        if re.search(r"(?i)(?:\*\*|\})[^0-9]*(?:is|was|equals|costs?)\s*\$?\d", final):
            return None
        if len(emphasized) != 1:
            return None
        content = next(filter(None, emphasized[0]), "")
        match = re.fullmatch(rf"\s*\$?({number})(?:\s+[a-zA-Z]+)?\s*", content)
        if not match:
            return None
        if re.search(r"(?i)\b(?:and|plus|minus|to)\s*\$?\d", final):
            return None
        return parse(match[1])
    if r"\boxed" in final or "**" in final:
        return None
    marked = bool(re.match(r"(?i)^(?:####|(?:the )?(?:final )?answer\b)", final))
    conclusion = bool(
        re.match(r"(?i)^(?:therefore|thus|so|hence),?\s+", final)
        or (
            len(lines) > 1 and re.fullmatch(r"(?i)#+\s*conclusion:?", lines[-2].strip())
        )
    )
    final = re.sub(
        r"(?i)^(?:####\s*)?(?:(?:the )?(?:final )?(?:answer|total)(?: is\b:?|:))?\s*",
        "",
        final,
    )
    final = final.removesuffix(".").strip()
    for left, right in [(r"\[", r"\]"), (r"\(", r"\)"), ("$$", "$$"), ("$", "$")]:
        if final.startswith(left) and final.endswith(right):
            final = final[len(left) : -len(right)].strip()
            break
    match = re.fullmatch(rf"(?i)(?:\\?\$\s*)?({number})(?:\s+([a-z]+))?", final)
    if match and (
        marked
        or not match[2]
        or match[2].lower()
        in ("dollar", "dollars", "miles", "hours", "minutes", "years")
    ):
        return parse(match[1])
    if not conclusion or "/" in final:
        return None
    # Accept a single value in a concluding sentence, or an explicit result
    # after a linking verb when earlier quantities describe the question.
    final = re.sub(r" #([-+0-9,.]+)$", r" \1", final)
    result = re.split(r"(?i)\b(?:is|was|will be)\s+", final)[-1]
    values = re.findall(rf"(?<![\w.,])({number})(?![\w,]|\.\d)", result)
    if not values or len(set(values)) != 1:
        return None
    return parse(values[0])


def validate_math(root, size, cases, sha):
    from collections import Counter

    meta = original_meta(root, size, sha)
    subset = [c for c in cases if c["template"] == "gsm8k"][40:]
    target = root / (size + "-gsm8k-validation.json")
    if len(subset) != 160 or target.exists():
        raise SystemExit("Expected 160 remaining cases and a new output path")
    counts = Counter()
    for i, c in enumerate(subset, 1):
        r = request(c, numeric=True)
        if "error" in r:
            raise SystemExit("Validation stopped: " + r["error"])
        counts[r["candidate"]] += 1
        counts["strict_correct"] += int(r["correct"])
        if i % 10 == 0:
            print(i, "/ 160", flush=True)
    with target.open("x") as out:
        json.dump(
            {
                "version": "numeric-v2",
                "meta": meta,
                "selection_sha256": digest(
                    json.dumps([c["id"] for c in subset]).encode()
                ),
                "counts": dict(counts),
            },
            out,
            indent=2,
        )
    print(target)


def capture_small(root, cases, sha):
    meta = original_meta(root, "small", sha)
    previous = json.loads((root / "small-diagnostic.json").read_text())
    subset = [c for c in cases if c["template"] == "gsm8k"][:40]
    selection = digest(json.dumps([c["id"] for c in subset]).encode())
    if (
        len(subset) != 40
        or previous["version"] != "diagnostic-v1"
        or previous["meta"] != meta
        or previous["results"]["gsm8k"]["selection_sha256"] != selection
    ):
        raise SystemExit("Diagnostic selection or profile mismatch")
    target = root / "small-gsm8k-private.json"
    if target.exists():
        raise SystemExit("Private capture already exists")
    rows = []
    for case in subset:
        r = request(case, diagnostic=True, capture=True)
        if "error" in r:
            raise SystemExit("Capture stopped: " + r["error"])
        rows.append(r)
        if len(rows) % 5 == 0:
            print(len(rows), "/ 40", flush=True)
    with target.open("x") as out:
        json.dump(
            {
                "version": "gsm8k-review-v2",
                "meta": meta,
                "selection_sha256": selection,
                "rows": rows,
            },
            out,
            indent=2,
        )
    print("Private review only:", target)
    from collections import Counter

    print("Candidate counts:", dict(Counter(r["candidate"] for r in rows)))


def diagnose(root, size, cases, sha):
    from collections import Counter

    meta = original_meta(root, size, sha)
    target = root / (size + "-diagnostic.json")
    if target.exists():
        raise SystemExit("Diagnostic already exists")
    results = {}
    for template in ("gsm8k", "comparison", "sst2"):
        subset = [c for c in cases if c["template"] == template]
        # The frozen manifest is shuffled. Sample before looking at outcomes.
        subset = subset[:40] if template == "gsm8k" else subset
        counts = Counter()
        for i, case in enumerate(subset, 1):
            row = request(case, diagnostic=True)
            if "error" in row:
                raise SystemExit("Diagnostic stopped: " + row["error"])
            counts[row["diagnosis"]] += 1
            if i % 10 == 0:
                print(template, i, "/", len(subset), flush=True)
        results[template] = {
            "counts": dict(counts),
            "selection_sha256": digest(json.dumps([c["id"] for c in subset]).encode()),
        }
    with target.open("x") as out:
        json.dump(
            {"version": "diagnostic-v1", "meta": meta, "results": results},
            out,
            indent=2,
        )
    print(target)


def main(action, root):
    if action == "prepare":
        return prepare(root)
    payload = (root / "cases.jsonl").read_bytes()
    sha = digest(payload)
    cases = list(map(json.loads, payload.splitlines()))
    if (
        sha != json.loads((root / "manifest.json").read_text())["manifest_sha256"]
        or len(cases) != 600
    ):
        raise SystemExit("Manifest mismatch")
    if action == "compare":
        compare(root, cases, sha)
    elif action.startswith("validate-"):
        validate_math(root, action.split("-")[1], cases, sha)
    elif action == "capture-small":
        capture_small(root, cases, sha)
    elif action.startswith("diagnose-"):
        diagnose(root, action.split("-")[1], cases, sha)
    else:
        run(root, action, cases, sha)


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
PY
