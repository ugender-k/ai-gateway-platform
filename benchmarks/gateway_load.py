"""Short closed batches against isolated loopback processes."""

import asyncio
import hashlib
import json
import math
import platform
import random
import secrets
import statistics
import subprocess
import sys
import time
from collections import Counter
from contextlib import ExitStack
from pathlib import Path

import httpx

from tests.smoke.tcp_smoke import server

CHAT = {
    "model": "mock-text",
    "messages": [{"role": "user", "content": "ping"}],
    "temperature": 0,
    "max_tokens": 128,
}
PATH = "/v1/chat/completions"


async def wave(client, base, width, stream):
    async def request():
        start = time.perf_counter()
        try:
            response = await client.post(base + PATH, json=CHAT | {"stream": stream})
            status = str(response.status_code)
            if status == "200":
                if stream:
                    events = [
                        line[6:]
                        for line in response.text.splitlines()
                        if line.startswith("data: ")
                    ]
                    assert events.pop() == "[DONE]"
                    assert (
                        "".join(
                            json.loads(e)["choices"][0]["delta"].get("content", "")
                            for e in events
                        )
                        == "OK"
                    )
                else:
                    assert response.json()["choices"][0]["message"]["content"] == "OK"
        except httpx.HTTPError as exc:
            status = type(exc).__name__
        return status, round((time.perf_counter() - start) * 1000, 3)

    start = time.perf_counter()
    samples = await asyncio.gather(*(request() for _ in range(width)))
    return {
        "elapsed_ms": round(1000 * (time.perf_counter() - start), 3),
        "samples": samples,
    }


async def run(path):
    key = secrets.token_hex(32)
    with path.open("x") as out, ExitStack() as stack:

        def emit(row):
            print(json.dumps(row), file=out, flush=True)

        emit(
            {
                "host": [
                    platform.system(),
                    platform.release(),
                    platform.machine(),
                    platform.python_version(),
                ],
                "revision": subprocess.check_output(
                    ["git", "rev-parse", "HEAD"], text=True
                ).strip(),
                "workload": hashlib.sha256(json.dumps(CHAT).encode()).hexdigest(),
                "started": time.time(),
            }
        )
        direct = stack.enter_context(
            server("services.mock_provider:app", MOCK_DELAY_MS="250", MOCK_TOKENS="128")
        )

        def gateway(**env):
            return stack.enter_context(
                server(
                    "ai_gateway.main:create_app",
                    GATEWAY_KEY=key,
                    UPSTREAM_URL=direct + "/v1",
                    **env,
                )
            )

        targets = {
            "direct": direct,
            "gateway": gateway(),
            "screen": gateway(GATEWAY_SCREENING="input"),
            "cache": gateway(MOCK_CACHE_ENTRIES="8"),
        }
        async with httpx.AsyncClient(
            headers={"Authorization": "Bearer " + key},
            limits=httpx.Limits(max_connections=1050, max_keepalive_connections=100),
            trust_env=False,
            timeout=30,
        ) as client:
            for base in targets.values():
                assert (await wave(client, base, 1, False))["samples"][0][0] == "200"
            for trial in range(5):
                for stream in (False, True):
                    for width in (1, 10, 50, 100, 250, 500, 1000):
                        arms = (
                            list(targets)
                            if width == 10 and not stream
                            else ["direct", "gateway"]
                        )
                        if trial % 2:
                            arms.reverse()
                        for arm in arms:
                            result = await wave(client, targets[arm], width, stream)
                            emit(
                                {
                                    "trial": trial,
                                    "stream": stream,
                                    "width": width,
                                    "arm": arm,
                                    **result,
                                }
                            )


def summary(path):
    rows = [json.loads(line) for line in path.read_text().splitlines()][1:]
    rng = random.Random(1729)
    for key in sorted({(r["stream"], r["width"], r["arm"]) for r in rows}):
        group = [r for r in rows if (r["stream"], r["width"], r["arm"]) == key]
        assert sorted(r["trial"] for r in group) == list(range(5))
        counts = Counter()
        tails = []
        for row in group:
            counts.update(s for s, _ in row["samples"])
            times = sorted(t for s, t in row["samples"] if s == "200")
            if times:
                tails.append(times[math.ceil(0.95 * len(times)) - 1])
        stats = []
        if len(tails) == 5:
            boot = sorted(
                statistics.median(rng.choices(tails, k=5)) for _ in range(2000)
            )
            stats = [statistics.median(tails), boot[50], boot[1949]]
        print(*key, dict(counts), stats)


if __name__ == "__main__":
    path = Path(sys.argv[1])
    if len(sys.argv) == 2:
        asyncio.run(run(path))
    summary(path)
