import io
import json
import os
import shutil
import subprocess
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from benchmarks.capacity import audit, figure
from benchmarks.queue_replay import candidate, compare

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/vllm-capacity.sh"


def client():
    ns = {"__name__": "fixture"}
    exec(SCRIPT.read_text().split("<<'PY'\n")[1].rsplit("\nPY", 1)[0], ns)  # noqa: S102 - embedded client in this repository
    return ns


def test_counters_and_failures():
    ns = client()
    metrics = ns["parse_metrics"](
        'vllm:num_requests_waiting{model_name="mock"} 2.0\nvllm:kv_cache_usage_perc 0.75\nvllm:num_requests_running NaN\nprivate_secret 99'
    )
    assert metrics == {"waiting": 2, "kv_fraction": 0.75}
    w = {
        "cap": 128,
        "seconds": 2,
        "samples": [metrics],
        "before": {"preemptions": 4},
        "after": {"preemptions": 1},
        "rows": [{"error": "EOFError"}] * 15
        + [{"tokens": 8, "latency_ms": 100, "ttft_ms": 20, "tpot_ms": None}],
    }
    summary = ns["summarize"](w)
    assert (summary["failed"], summary["off_target"], summary["tokens_per_second"]) == (
        15,
        1,
        4,
    )
    assert summary["peak_waiting"] == 2
    assert all(
        summary[k] is None
        for k in ("preemptions", "mean_queue_ms", "mean_gpu_pct", "p95_tpot_ms")
    )


def test_stream(monkeypatch):
    ns = client()
    monkeypatch.setenv("MODEL", "test")
    role = b'data: {"model":"test","choices":[{"delta":{"role":"assistant"}}]}\n'
    chunk = b'data: {"model":"test","choices":[{"delta":{"content":"a"},"finish_reason":"length"}]}\n'
    usage = b'data: {"model":"test","choices":[],"usage":{"completion_tokens":4}}\n'
    done = b"data: [DONE]\n"
    with pytest.raises(EOFError):
        ns["stream"](io.BytesIO(role + chunk + usage), 0)
    with pytest.raises(ValueError):
        ns["stream"](io.BytesIO(role + chunk + done), 0)
    with monkeypatch.context() as patch:
        ticks = iter([1, 4])
        patch.setattr(time, "perf_counter", lambda: next(ticks))
        row = ns["stream"](io.BytesIO(role + chunk + chunk + usage + done), 0)
    assert row["ttft_ms"] == 1000 and row["tpot_ms"] == 1000


def test_capacity_pair(tmp_path):
    ns = client()

    class Server(ThreadingHTTPServer):
        request_queue_size = 64

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(
                b"vllm:num_preemptions_total 3\nvllm:num_requests_running 1\n"
            )

        def do_POST(self):
            assert self.headers["Authorization"] == "Bearer local-secret"
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            assert payload["ignore_eos"] and payload["stream_options"]["include_usage"]
            self.send_response(200)
            self.end_headers()
            for choices in (
                [{"delta": {"content": "private-answer"}}],
                [{"delta": {"content": "x"}, "finish_reason": "length"}],
                [],
            ):
                event = {"model": payload["model"], "choices": choices}
                if not choices:
                    event["usage"] = {"completion_tokens": payload["max_tokens"]}
                self.wfile.write(("data: " + json.dumps(event) + "\n\n").encode())
            self.wfile.write(b"data: [DONE]\n\n")

        def log_message(self, *args):
            pass

    server = Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    shutil.copy(SCRIPT, tmp_path)
    (tmp_path / "vllm-vm.sh").write_text(
        f"""echo "export MODEL=$FAKE PORT={server.server_port} REVISION=a TOKENIZER=a SERVING='test;seqs=$LIMIT;gpu=0' PROFILE_API_KEY=local-secret" """
    )
    gpu = tmp_path / "nvidia-smi"
    gpu.write_text(
        "#!/bin/sh\ntest -z \"$PROFILE_API_KEY\" || exit 1\necho 'N/A, 4096, 16384'\n"
    )
    gpu.chmod(0o700)

    def call(action, limit=16, check=True):
        env = dict(
            os.environ,
            PATH=str(tmp_path) + os.pathsep + os.environ["PATH"],
            FAKE=ns["MODELS"].get(action.split("-")[-1], ""),
            LIMIT=str(limit),
        )
        env.pop("SUDO_USER", None)
        return subprocess.run(
            ["bash", SCRIPT.name, action],
            cwd=tmp_path,
            env=env,
            check=check,
            capture_output=True,
            timeout=90,
        )

    try:
        call("small")
        root = tmp_path / "vm-capacity"
        path = root / "small.json"
        raw = json.loads(path.read_text())
        assert len(raw["windows"]) == 30
        assert raw["meta"]["device"] == "N/A, 4096, 16384"
        assert call("small", 4, False).returncode
        raw["windows"].pop()
        path.write_text(json.dumps(raw))
        call("small")
        assert json.loads(path.read_text())["windows"][:-1] == raw["windows"]
        call("large")
        call("compare")
        with zipfile.ZipFile(root / "capacity-results.zip") as z:
            for name in z.namelist():
                assert all(
                    word not in z.read(name)
                    for word in (
                        b"private-answer",
                        b"local-secret",
                        b"sorting algorithms",
                    )
                )
            report = json.loads(z.read("summary.json"))
            for size in ns["MODELS"]:
                assert len(report[size]) == 10
                for condition in report[size]:
                    assert condition["median_tokens_per_second"] > 0
                    assert len(condition["trials"]) == 3
                    assert all(t["preemptions"] == 0 for t in condition["trials"])
        result = audit(root / "capacity-results.zip")
        assert len(result["models"]["small"]["conditions"]) == 10
        assert "512" in figure(result)
        with (
            zipfile.ZipFile(tmp_path / "bad.zip", "w") as out,
            zipfile.ZipFile(root / "capacity-results.zip") as source,
        ):
            for name in source.namelist():
                data = source.read(name)
                if name == "small.json":
                    damaged = json.loads(data)
                    damaged["windows"][0]["workload"] = "invalid"
                    data = json.dumps(damaged)
                out.writestr(name, data)
        with pytest.raises(ValueError, match="prompt hash"):
            audit(tmp_path / "bad.zip")
        assert call("queue32-small", check=False).returncode
        call("queue16-small")
        call("queue16-large")
        call("queue16-compare")
        with zipfile.ZipFile(tmp_path / "vm-queue16" / "queue16-results.zip") as z:
            queue = json.loads(z.read("small.json"))
            assert len(queue["windows"]) == 9
            assert {w["workers"] for w in queue["windows"]} == {8, 16, 32}
            assert all(
                len(w["rows"]) == 96 and w["cap"] == 512 for w in queue["windows"]
            )
        assert (
            audit(tmp_path / "vm-queue16" / "queue16-results.zip")["protocol"]
            == "queue16-v1"
        )
        for action in ("small", "large", "compare"):
            call("queue32-" + action, 32)
        paths = [tmp_path / f"vm-queue{n}" / f"queue{n}-results.zip" for n in (16, 32)]
        paired = compare(paths, [100])
        assert len(paired["models"]["large"]["32"]["observations"]) == 3
        with pytest.raises(ValueError, match="wrong archive"):
            compare(paths[::-1], [100])
        raw["windows"][0]["workers"] = 99
        path.write_text(json.dumps(raw))
        assert call("compare", check=False).returncode
    finally:
        server.shutdown()
        server.server_close()


def test_screening_rejects_tail_violations():
    low = {"workers": 8, "worst_trial_p95_ms": 99, "min_tps": 400}
    high = {"workers": 16, "worst_trial_p95_ms": 151, "min_tps": 900}
    assert candidate([high, low], 150) == low
    assert candidate([low, high], 151) == high
    assert candidate([low, high], 80) is None
    assert candidate([low, dict(low, workers=4)], 100)["workers"] == 4
    with pytest.raises(ValueError):
        candidate([low], float("nan"))
