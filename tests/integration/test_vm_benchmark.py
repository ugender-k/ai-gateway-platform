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

from benchmarks.analyze import analyze, chart, math_validation, paired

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
            FAKE=ns["models"].get(
                action.removeprefix("validate-")
                .removeprefix("diagnose-")
                .removeprefix("capture-"),
                "",
            ),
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
        original = (root / "results.zip").read_bytes()
        run = call("capture-small")
        assert b"PRIVATE_" not in run.stdout
        private = root / "small-gsm8k-private.json"
        assert private.stat().st_mode & 0o777 == 0o600
        assert (
            "PRIVATE_PROMPT" not in private.read_text()
            and "local-secret" not in private.read_text()
        )
        rows = json.loads(private.read_text())["rows"]
        assert len(rows) == 40 and all(r["tail"] == "PRIVATE_OUTPUT" for r in rows)
        assert call("capture-small", False).returncode
        assert (root / "results.zip").read_bytes() == original
        for size in ("small", "large"):
            call("validate-" + size)
            summary = (root / (size + "-gsm8k-validation.json")).read_text()
            assert "PRIVATE_" not in summary and "local-secret" not in summary
            assert json.loads(summary)["counts"] == {
                "strict_correct": 0,
                "unparsed": 160,
            }
            assert call("validate-" + size, False).returncode
        summary = math_validation(root / "results.zip", root)
        assert summary["small"]["parsed"] == 0
        target = root / "small-gsm8k-validation.json"
        original = json.loads(target.read_text())
        for bad in (
            {"selection_sha256": "bad"},
            {"counts": {"match": 161, "strict_correct": 0}},
            {"meta": {}},
        ):
            target.write_text(json.dumps(original | bad))
            with pytest.raises(ValueError):
                math_validation(root / "results.zip", root)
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


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("work 19\n#### 1,000.00", "1000.00"),
        (r"\[\boxed{400}\]", "400"),
        ("\\[\n\\boxed{-20}\n\\]", "-20"),
        ("Therefore, the answer is 400.", "400"),
        ("The total is 400 dollars.", "400"),
        ("**Final Answer:** $25.50", "25.50"),
        ("400 or 500", None),
        ("x = 400", None),
        ("400/500", None),
        ("He used 400 apples.", None),
        ("12,34", None),
        ("40%", None),
        (r"\boxed{40", None),
        ("400\nCheck 2", None),
    ],
)
def test_numeric_candidate(text, expected):
    value = client()["extract_numeric"](text)
    assert (str(value) if value is not None else None) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Therefore, she will need **6 bags** for 30 items.", 6),
        ("So, he receives $75 in change.", 75),
        ("#### The final answer is: 12", 12),
        ("Therefore, the distance between point 4 and point 5 is 81 meters.", 81),
        (r"Thus, the sum is $\boxed{28}$.", 28),
        ("Therefore, the value is between 7 and 11.", None),
        ("Thus, 4 + 7 = 11", None),
        ("So, she bought 3 pens and 6 books.", None),
        ("Therefore, the **3** boxes cost 12 dollars.", None),
        ("There is no additional cost.", None),
    ],
)
def test_conclusion_parser(text, expected):
    assert client()["extract_numeric"](text) == expected
