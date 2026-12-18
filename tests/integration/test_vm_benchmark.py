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

from benchmarks.analyze import analyze, chart, paired

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/vllm-benchmark.sh"


def client():
    ns = {"__name__": "fixture"}
    exec(SCRIPT.read_text().split("<<'PY'\n")[1].rsplit("\nPY", 1)[0], ns)  # noqa: S102 - repository-owned embedded Python
    return ns


def test_stream_validation(monkeypatch):
    ns = client()
    monkeypatch.setenv("MODEL", "test")
    data = b'data: {"model":"test","choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}\n'
    with pytest.raises(EOFError):
        ns["read_stream"](io.BytesIO(data), time.perf_counter())
    with pytest.raises(ValueError):
        ns["read_stream"](io.BytesIO(data + b"data: [DONE]\n"), time.perf_counter())
    grade = ns["grade"]
    c = {"task": "gsm8k", "gold": "1000"}
    assert grade(c, "work\n#### 1,000.0") == (True, True)
    assert grade(c, "1000") == (False, False)
    assert grade(
        {"task": "sst2", "template": "sst2", "gold": "positive"}, "Positive."
    ) == (
        False,
        True,
    )


def test_vm_pair(tmp_path):
    ns = client()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            assert self.headers["Authorization"] == "Bearer local-secret"
            assert payload["stream_options"]["include_usage"]
            self.send_response(200)
            self.end_headers()
            for event in [
                {"choices": [{"delta": {"role": "assistant"}}]},
                {
                    "choices": [
                        {
                            "delta": {"content": "PRIVATE_OUTPUT"},
                            "finish_reason": "stop",
                        }
                    ]
                },
                {"choices": [], "usage": {"completion_tokens": 3}},
            ]:
                self.wfile.write(
                    (
                        "data: "
                        + json.dumps(dict(model=payload["model"], **event))
                        + "\n\n"
                    ).encode()
                )
            self.wfile.write(b"data: [DONE]\n\n")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    shutil.copy(SCRIPT, tmp_path)
    (tmp_path / "vllm-vm.sh").write_text(
        f'echo "export MODEL=$FAKE PORT={server.server_port} REVISION=a TOKENIZER=b SERVING=gpu=0 PROFILE_API_KEY=local-secret"'
    )
    gpu = tmp_path / "nvidia-smi"
    gpu.write_text("#!/bin/sh\necho 'N/A, 4096, 16000'\n")
    gpu.chmod(0o700)
    root = tmp_path / "vm-benchmark"
    root.mkdir()
    cases = [
        {
            "id": str(i),
            "prompt": f"PRIVATE_PROMPT{i}",
            "template": t,
            "task": t,
            "gold": "yes",
        }
        for i, t in enumerate(
            ["addition", "comparison"] * 100 + ["gsm8k"] * 200 + ["sst2"] * 200
        )
    ]
    data = b"".join((json.dumps(c) + "\n").encode() for c in cases)
    (root / "cases.jsonl").write_bytes(data)
    (root / "manifest.json").write_text(
        json.dumps({"manifest_sha256": ns["digest"](data)})
    )

    def call(action, check=True):
        env = dict(
            os.environ,
            FAKE=ns["models"].get(action.removeprefix("diagnose-"), ""),
            PATH=str(tmp_path) + os.pathsep + os.environ["PATH"],
        )
        env.pop("SUDO_USER", None)
        return subprocess.run(
            ["bash", SCRIPT.name, action],
            cwd=tmp_path,
            env=env,
            check=check,
            capture_output=True,
        )

    try:
        call("small")
        assert call("small", False).returncode
        call("large")
        call("compare")
        call("diagnose-small")
        diag = (root / "small-diagnostic.json").read_text()
        assert "PRIVATE_" not in diag and "local-secret" not in diag
        assert json.loads(diag)["results"]["gsm8k"]["counts"] == {"unparsed": 40}
        assert call("diagnose-small", False).returncode
        stats = analyze(root / "results.zip")
        assert stats["normalized_pairs"] == {"neither": 600}
        assert stats["models"]["small"]["load"][0]["gpu_pct"] is None
        assert "GSM8K" in chart(stats)
        row = json.loads((root / "small.jsonl").read_text().splitlines()[0])
        with pytest.raises(ValueError, match="unpaired"):
            paired([row], [dict(row, prompt_sha256="bad")])
        with pytest.raises(ValueError, match="duplicate"):
            paired([row, row], [row, row])
        with zipfile.ZipFile(root / "results.zip") as z:
            assert "cases.jsonl" not in z.namelist()
            for name in z.namelist():
                assert all(
                    marker not in z.read(name)
                    for marker in (b"PRIVATE_", b"local-secret")
                )
            report = json.loads(z.read("comparison.json"))
            assert report["quality"]["gsm8k"]["small"]["output_tokens"] == 600
            assert report["large"]["load"][2]["output_tokens"] == 36
            assert report["large"]["load"][2]["mean_gpu_pct"] is None
        (root / "cases.jsonl").write_bytes(data + b"\n")
        assert call("compare", False).returncode
    finally:
        server.shutdown()
        server.server_close()


def test_diagnostic_categories():
    grade = client()["diagnostic_label"]
    case = {"task": "gsm8k", "template": "gsm8k", "gold": "400"}
    assert grade(case, "work\n#### 400") == "strict_correct"
    assert grade(case, r"\boxed{400}") == "alternate_numeric_match"
    assert grade(case, "#### 500") == "wrong_canonical_number"
    assert grade(case, "we used 400 apples") == "unparsed"
    assert (
        grade({"task": "synthetic", "template": "comparison", "gold": "yes"}, "Yes.")
        == "format_only"
    )
