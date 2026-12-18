import json

import httpx
import pytest

from benchmarks.gateway_load import summary, wave


@pytest.mark.anyio
async def test_batch_counts_transport_and_http_failures():
    replies = iter([503, 200, 0])

    async def send(request):
        code = next(replies)
        if not code:
            raise httpx.ConnectError("offline")
        return httpx.Response(code, json={"choices": [{"message": {"content": "OK"}}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(send)) as client:
        row = await wave(client, "http://mock", 3, False)
    assert [s for s, _ in row["samples"]] == ["503", "200", "ConnectError"]


def test_failure_only_pass_suppresses_latency(tmp_path, capsys):
    path = tmp_path / "samples.jsonl"
    rows = [
        {
            "stream": False,
            "width": 1,
            "arm": "gateway",
            "trial": i,
            "samples": [["200" if i else "503", 12]],
        }
        for i in range(5)
    ]
    path.write_text("{}\n" + "\n".join(map(json.dumps, rows)))
    summary(path)
    output = capsys.readouterr().out
    assert (
        "'503': 1" in output and "'200': 4" in output and output.strip().endswith("[]")
    )
