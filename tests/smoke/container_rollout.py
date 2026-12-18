"""Replace a gateway container during SSE using the locally built Compose image."""

import os
import secrets
import subprocess
import time
from contextlib import ExitStack

import httpx


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True, timeout=35).strip()


def main():
    image = docker("compose", "images", "-q", "gateway").splitlines()[0]
    network = "rollout-" + secrets.token_hex(8)
    with ExitStack() as stack:
        docker("network", "create", network)
        stack.callback(docker, "network", "rm", network)

        def start(target, *options):
            cid = docker(
                "run",
                "-d",
                "--network",
                network,
                "-p",
                "127.0.0.1::8000",
                *options,
                image,
                target,
                "--host",
                "0.0.0.0",
                "--no-access-log",
                "--timeout-graceful-shutdown",
                "10",
                *(["--factory"] if target.endswith("create_app") else []),
            )
            stack.callback(docker, "rm", "-f", cid)
            base = "http://" + docker("port", cid, "8000/tcp")
            probe = "/readyz" if target.endswith("create_app") else "/healthz"
            with httpx.Client(trust_env=False, timeout=1) as probe_client:
                for _ in range(100):
                    try:
                        if probe_client.get(base + probe).status_code == 200:
                            return cid, base
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.1)
            raise RuntimeError("Container failed readiness probe")

        start(
            "services.mock_provider:app",
            "--network-alias",
            "upstream",
            "-e",
            "MOCK_CHUNK_DELAY_MS=1500",
        )

        def replica():
            return start(
                "ai_gateway.main:create_app",
                "-e",
                "GATEWAY_KEY",
                "-e",
                "UPSTREAM_URL=http://upstream:8000/v1",
            )

        old, first = replica()
        peer, second = replica()
        client = stack.enter_context(
            httpx.Client(
                trust_env=False,
                timeout=15,
                headers={"Authorization": "Bearer " + os.environ["GATEWAY_KEY"]},
            )
        )
        path = "/v1/chat/completions"
        payload = {
            "model": "gateway-default",
            "messages": [{"role": "user", "content": "ping"}],
        }

        def verify(base):
            assert client.get(base + "/readyz").json() == {"ready": True}
            result = client.post(base + path, json=payload)
            result.raise_for_status()
            assert result.json()["choices"][0]["message"]["content"] == "OK"

        with client.stream(
            "POST", first + path, json=payload | {"stream": True}
        ) as stream:
            stream.raise_for_status()
            lines = stream.iter_lines()
            assert next(lines).startswith("data: ")
            docker("kill", "--signal=TERM", old)
            verify(second)
            assert docker("inspect", "-f", "{{.State.Running}}", old) == "true"
            assert "data: [DONE]" in list(lines)
        assert docker("wait", old) in {"0", "143"}
        _, replacement = replica()
        verify(replacement)
        docker("kill", peer)
        assert docker("wait", peer) == "137"
        verify(replacement)
        print(
            "Container stream drained, peer served during drain, replacement survived peer loss"
        )


if __name__ == "__main__":
    main()
