"""Sequential loopback-only vLLM pilot. No response text or prompts in output."""

import argparse
import hashlib
import json
import os
import re
import time
from decimal import Decimal
from pathlib import Path

import httpx
from pydantic import ValidationError

from ai_gateway.contracts import Completion


def judge(task, answer, gold):
    if task == "gsm8k":
        pattern = r"####\s*(-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*$"
        match = re.search(pattern, answer)
        return bool(match and Decimal(match[1].replace(",", "")) == Decimal(gold))
    return answer.strip() == gold


def load_cases(path):
    cases = [json.loads(line) for line in path.read_text().splitlines()]
    if not cases or len({c["id"] for c in cases}) != len(cases):
        raise ValueError("expected unique case IDs")
    for c in cases:
        if c["task"] not in {"gsm8k", "sst2", "synthetic"} or c["split"] != "pilot":
            raise ValueError("pilot tasks only")
        if (
            not re.fullmatch("[a-zA-Z0-9_.-]{1,100}", c["id"])
            or not c["prompt"].strip()
            or not c["gold"].strip()
        ):
            raise ValueError("invalid case")
        if c["task"] == "gsm8k" and not re.fullmatch(r"-?\d+(?:\.\d+)?", c["gold"]):
            raise ValueError("numeric gold required")
        if c["task"] == "sst2" and c["gold"] not in ("positive", "negative"):
            raise ValueError("invalid class")
    return cases


def run(client, args):
    cases = load_cases(args.manifest)
    response = client.get("/models")
    response.raise_for_status()
    if args.model not in {m["id"] for m in response.json()["data"]}:
        raise ValueError("served model mismatch")
    metadata = {
        "model": args.model,
        "revision": args.revision,
        "tokenizer": args.tokenizer,
        "serving": args.serving,
        "manifest_sha256": hashlib.sha256(args.manifest.read_bytes()).hexdigest(),
        "evaluator": "pilot-v1",
        "temperature": 0,
        "max_tokens": args.max_tokens,
        "seed": 1729,
    }
    with args.out.open("x") as f:
        for case in cases:
            row = {
                **metadata,
                "task": case["task"],
                "template": case.get("template", case["task"]),
                "case_id": case["id"],
                "split": "pilot",
                "prompt_sha256": hashlib.sha256(case["prompt"].encode()).hexdigest(),
                "valid": False,
                "correct": False,
                "gpu_ms": None,
                "started_ns": time.time_ns(),
            }
            start = time.perf_counter_ns()
            try:
                response = client.post(
                    "/chat/completions",
                    json={
                        "messages": [{"role": "user", "content": case["prompt"]}],
                        "model": args.model,
                        "temperature": 0,
                        "seed": 1729,
                        "max_tokens": args.max_tokens,
                        "stream": False,
                    },
                )
                row["status"] = response.status_code
                response.raise_for_status()
                result = Completion.model_validate_json(response.content, strict=True)
                if result.model != args.model:
                    raise ValueError("model mismatch")
                row["valid"] = True
                row["correct"] = judge(
                    case["task"], result.choices[0].message.content, case["gold"]
                )
                row["usage"] = result.usage.model_dump() if result.usage else None
            except (httpx.HTTPError, ValidationError, ValueError) as exc:
                row["error"] = type(exc).__name__
            row["latency_ms"] = (time.perf_counter_ns() - start) / 1e6
            f.write(json.dumps(row) + "\n")
            f.flush()
            if row.get("status") in (401, 403, 404) or "status" not in row:
                raise RuntimeError("provider unavailable, retained partial run")


def main():
    parser = argparse.ArgumentParser()
    for field in ["manifest", "out"]:
        parser.add_argument("--" + field, required=True, type=Path)
    for field in ["model", "revision", "tokenizer", "serving"]:
        parser.add_argument("--" + field, required=True)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--max-tokens", type=int, default=256)
    args = parser.parse_args()
    if not 1 <= args.max_tokens <= 4096 or not 1 <= args.port <= 65535:
        parser.error("invalid limit or port")
    headers = {}
    if key := os.getenv("PROFILE_API_KEY"):
        headers["Authorization"] = "Bearer " + key
    with httpx.Client(
        base_url=f"http://127.0.0.1:{args.port}/v1/",
        headers=headers,
        timeout=60,
        trust_env=False,
        follow_redirects=False,
    ) as client:
        run(client, args)


if __name__ == "__main__":
    main()
