import json

import pytest

from benchmarks.sustained import percentile, summarize


def test_nearest_rank():
    assert percentile([]) is None
    assert percentile(list(range(20, 0, -1))) == 19


def test_summary_preserves_failed_calls_and_excludes_warmup(tmp_path, capsys):
    path = tmp_path / "trial.jsonl"
    rows = [
        {"trials": 1, "rate": 1, "warmup": 1, "seconds": 2},
        [0, -1, "direct", "200", 1, 1],
        [0, -1, "gateway", "200", 1, 900],
        [0, 0, "gateway", "200", 1, 253],
        [0, 0, "direct", "200", 1, 250],
        [0, 1, "direct", "200", 1, 235],
        [0, 1, "gateway", "503", 1, 3],
        {"trial": 0},
    ]
    path.write_text("\n".join(map(json.dumps, rows)))
    summarize(path)
    result = capsys.readouterr().out
    assert "'503': 1" in result
    assert "paired 1 delta p95 ms 3" in result
    for invalid in (rows[:-1], rows + [rows[1]], rows[:2] + rows[3:]):
        path.write_text("\n".join(map(json.dumps, invalid)))
        with pytest.raises(ValueError):
            summarize(path)
