import json
from types import SimpleNamespace

import httpx
import pytest

from ai_gateway.profiling import Observation, mixture_probability, summarize
from benchmarks.profile import judge, run


def test_profile_bounds():
    data = [Observation(True, True, 5, 2)] * 58
    assert summarize(data, "r", 10) is None
    evidence = summarize(data + [Observation(False, False, 100, 3)], "r", 10)
    assert evidence.p95_upper_ms == 100
    assert 0 < evidence.reliability_lower < evidence.quality_lower < 1
    assert summarize([Observation(False, False, 3, 1)] * 60, "r", 10) is None
    assert mixture_probability(1, 3, 1.5) == 0.25
    assert mixture_probability(1, 3, 4) is None
    assert mixture_probability(2, 2, 2) is None


def test_grade():
    assert judge("gsm8k", "answer\n#### 1,002.0", "1002")
    assert not judge("gsm8k", "1002", "1002")
    assert not judge("sst2", "positive or negative", "negative")


def test_vm_command(tmp_path):
    source = tmp_path / "pilot.jsonl"
    source.write_text(
        "".join(
            json.dumps(
                {
                    "id": str(i),
                    "task": "sst2",
                    "split": "pilot",
                    "prompt": "secret-input",
                    "gold": "positive",
                }
            )
            + "\n"
            for i in range(2)
        )
    )
    args = SimpleNamespace(
        manifest=source,
        out=tmp_path / "run.jsonl",
        model="fixture",
        revision="1",
        tokenizer="t",
        serving="cpu",
        max_tokens=8,
    )
    calls = []

    def serve(r):
        calls.append(r.url.path)
        if r.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "fixture"}]})
        if len(calls) == 3:
            return httpx.Response(500, text="private-error")
        return httpx.Response(
            200,
            json={
                "model": "fixture",
                "id": "mock",
                "created": 1,
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "positive"},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    with httpx.Client(
        base_url="http://test/v1/", transport=httpx.MockTransport(serve)
    ) as client:
        run(client, args)
        with pytest.raises(FileExistsError):
            run(client, args)
    raw = args.out.read_text()
    assert all(s not in raw for s in ["secret-input", "positive", "private-error"])
    a, b = map(json.loads, raw.splitlines())
    assert (
        a["correct"] and a["gpu_ms"] is None and not b["valid"] and b["status"] == 500
    )


def test_pair_preserves_missing_and_rejects_mismatch():
    from benchmarks.pilot import generate, pair

    assert len(list(generate())) == 200
    row = {
        "case_id": "a",
        "model": "m",
        "revision": "r",
        "tokenizer": "t",
        "serving": "s",
        "manifest_sha256": "hash",
        "temperature": 0,
        "max_tokens": 8,
        "seed": 1,
        "evaluator": "v1",
        "task": "synthetic",
        "prompt_sha256": "h",
        "split": "pilot",
    }
    joined = list(pair([row, row | {"case_id": "b"}], [row | {"model": "other"}]))
    assert joined[0]["paired"] and joined[1]["right"] is None
    with pytest.raises(ValueError):
        list(pair([row], [row | {"seed": 2}]))
    with pytest.raises(ValueError):
        list(pair([row, row], [row]))
