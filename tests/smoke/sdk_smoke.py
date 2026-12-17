"""Loopback SDK check for the Compose mock deployment."""

import os
from time import perf_counter

import httpx
from openai import OpenAI


def verify(base_url: str, key: str) -> None:
    with OpenAI(
        http_client=httpx.Client(trust_env=False),
        api_key=key,
        base_url=base_url,
        max_retries=0,
        timeout=10,
    ) as client:
        ids = {row.id for row in client.models.list()}
        assert ids == {"mock-text", "gateway-default"}
        result = client.chat.completions.create(
            model="gateway-default", messages=[{"role": "user", "content": "ping"}]
        )
        assert result.model == "mock-text" and result.choices[0].message.content == "OK"
        assert result.usage and result.usage.total_tokens == 9
        assert result._request_id
        print("Mock SDK smoke passed")
        start = perf_counter()
        times = []
        parts = []
        with client.chat.completions.create(
            model="gateway-default",
            messages=[{"role": "user", "content": "ping"}],
            stream=True,
        ) as stream:
            for chunk in stream:
                assert chunk.model == "mock-text"
                times.append(round((perf_counter() - start) * 1000, 2))
                parts.append(chunk.choices[0].delta.content)
                reason = chunk.choices[0].finish_reason
        assert parts == ["O", "K", None] and reason == "stop"
        print("Mock SDK stream passed, event arrival times (ms)", times)


if __name__ == "__main__":
    verify("http://127.0.0.1:8000/v1", os.environ["GATEWAY_KEY"])
