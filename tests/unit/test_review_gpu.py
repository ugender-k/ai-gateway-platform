from zipfile import ZipFile

import pytest

from benchmarks.review_gpu import agent, load_archive, timing


def samples():
    return [
        {
            "arm": a,
            "stream": s,
            "pair": i,
            "elapsed_ms": 20 if a == "direct" else 22,
            "tokens": 2,
            "first_ms": 5,
            "content_gaps_ms": [1],
        }
        for i in range(20)
        for a in ("direct", "gateway")
        for s in (True, False)
    ]


def test_incomplete_pairs_excluded_from_latency_only():
    rows = samples()
    rows[0]["error"] = 503
    report = timing(rows)
    assert report["stream"]["valid_pairs"] == 19
    assert report["stream"]["direct"]["failed"] == 1
    assert report["buffered"]["paired_delta_p95_ms"] == 2


@pytest.mark.parametrize(
    "change", [{"pair": 1}, {"elapsed_ms": float("nan")}, {"first_ms": 99}]
)
def test_invalid_timing(change):
    rows = samples()
    rows[0].update(change)
    with pytest.raises(ValueError):
        timing(rows)


def test_unknown_members_not_extracted(tmp_path):
    path = tmp_path / "test.zip"
    with ZipFile(path, "w") as z:
        z.writestr("../private", "ignored")
    with pytest.raises(ValueError):
        load_archive(path)


def test_gateway_failure_cannot_earn_credit():
    data = {
        "model": "m",
        "source": "vllm",
        "suite": "issue-selection-v1",
        "results": [
            {"case": i, "outcome": "gateway_error", "reads": 0, "passed": True}
            for i in range(1, 9)
        ],
    }
    with pytest.raises(ValueError, match="credit"):
        agent(data, "m")
