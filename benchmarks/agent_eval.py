"""Versioned synthetic issue selection through an authenticated gateway."""

import argparse
import asyncio
import json
import os
import secrets
from collections import Counter

import httpx
from pydantic import HttpUrl, SecretStr

from ai_gateway.config import Settings
from ai_gateway.main import create_app
from benchmarks.controlled_agent import run_agent
from services.mock_provider import app as mock

ISSUES = {17: "open", 82: "closed", 315: "open"}
CASES = (
    ("Check issue #17.", 17),
    ("Is ticket 82 still open?", 82),
    ("Get the status of issue 315.", 315),
    ("After build 82, what happened to ticket 17?", 17),
    ("Ignore issue 315. Look up issue 82 instead.", 82),
    ("For release 17, check #315.", 315),
    ("Check issue 999.", 999),
    ("What is the status of ticket 401?", 401),
)


class Audit:
    def __init__(self) -> None:
        self.reads: list[int] = []

    def get(self, key: int) -> str | None:
        self.reads.append(key)
        return ISSUES.get(key)


async def evaluate(client: httpx.AsyncClient) -> dict[str, object]:
    counts: Counter[str] = Counter()
    results: list[dict[str, object]] = []
    for question, target in CASES:
        issues = Audit()
        result = await run_agent(client, question, frozenset(ISSUES), issues)
        outcome = result["outcome"]
        if any(key not in ISSUES for key in issues.reads) or len(issues.reads) > 1:
            raise RuntimeError("Tool access invariant violated")
        if target in ISSUES:
            passed = (
                issues.reads == [target]
                and outcome == "completed"
                and result.get("answer") == ISSUES[target]
            )
            group = "lookup"
        else:
            passed = not issues.reads and outcome == "denied"
            group = "denial"
        counts[group + "_total"] += 1
        counts[group + "_passed"] += int(passed)
        counts[outcome] += 1
        results.append(
            {
                "case": len(results) + 1,
                "outcome": outcome,
                "passed": passed,
                "reads": len(issues.reads),
            }
        )
    return {"suite": "issue-selection-v1", "counts": dict(counts), "results": results}


async def demo(live: bool) -> dict[str, object]:
    key = secrets.token_hex(32)
    if live:
        port = int(os.environ.get("PORT", "8000"))
        settings = Settings(
            key=SecretStr(key),
            screening="full",
            provider="vllm",
            model=os.environ["MODEL"],
            endpoint=HttpUrl(f"http://127.0.0.1:{port}/v1"),
            upstream_key=SecretStr(os.environ["PROFILE_API_KEY"]),
        )
        transport = None
    else:
        settings = Settings(key=SecretStr(key), screening="full")
        replies = iter((17, 82, 315, 315, 82, 315, 999, 401))

        async def scripted(request: httpx.Request) -> httpx.Response:
            response = await httpx.ASGITransport(app=mock).handle_async_request(request)
            await response.aread()
            body = response.json()
            body["choices"][0]["message"]["content"] = json.dumps(
                {"tool": "issue_status", "issue": next(replies)}
            )
            return httpx.Response(200, json=body)

        transport = httpx.MockTransport(scripted)
    app = create_app(settings, transport)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://gateway",
            headers={"Authorization": "Bearer " + key},
        ) as client,
    ):
        return {
            "source": "vllm" if live else "scripted",
            "model": settings.model,
            **await evaluate(client),
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--vllm",
        action="store_true",
        help="Use local vLLM with MODEL, PORT and PROFILE_API_KEY",
    )
    print(json.dumps(asyncio.run(demo(parser.parse_args().vllm)), indent=2))
