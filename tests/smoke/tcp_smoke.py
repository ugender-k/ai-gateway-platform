"""Start isolated loopback servers on ephemeral ports. No Docker or external keys."""

import os
import secrets
import socket
import subprocess
import sys
import time
from contextlib import ExitStack, contextmanager

import httpx


@contextmanager
def server(target, *, processes=None, **env):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        port = sock.getsockname()[1]
        command = [
            sys.executable,
            "-m",
            "uvicorn",
            target,
            "--fd",
            str(sock.fileno()),
            "--no-access-log",
            "--timeout-graceful-shutdown",
            "2",
        ]
        if target.endswith("create_app"):
            command.append("--factory")
        process = subprocess.Popen(
            command,
            pass_fds=(sock.fileno(),),
            env={"PATH": os.environ["PATH"], "PYTHONPATH": "src:.", **env},
        )
        # Only the child should keep the listener alive after startup.
        sock.close()
        try:
            base = f"http://127.0.0.1:{port}"
            with httpx.Client(trust_env=False, timeout=0.2) as client:
                for _ in range(100):
                    if process.poll() is not None:
                        raise RuntimeError("server startup failed")
                    try:
                        if client.get(base + "/healthz").status_code == 200:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.05)
                else:
                    raise TimeoutError("health check")
            if processes is not None:
                processes.append(process)
            yield base
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                    raise


def main():
    from sdk_smoke import verify

    key = secrets.token_hex(32)
    with ExitStack() as stack:
        mock = stack.enter_context(
            server("services.mock_provider:app", MOCK_CHUNK_DELAY_MS="500")
        )
        gateway = stack.enter_context(
            server(
                "ai_gateway.main:create_app",
                GATEWAY_KEY=key,
                UPSTREAM_URL=mock + "/v1",
                MAX_ACTIVE="1",
                MAX_PENDING="0",
            )
        )
        verify(gateway + "/v1", key)
        with httpx.Client(
            base_url=gateway,
            trust_env=False,
            headers={"Authorization": "Bearer " + key},
        ) as client:
            path = "/v1/chat/completions"
            payload = {
                "model": "gateway-default",
                "messages": [{"role": "user", "content": "ping"}],
            }
            with client.stream("POST", path, json=payload | {"stream": True}) as stream:
                stream.raise_for_status()
                lines = stream.iter_lines()
                assert next(lines).startswith("data: ")
                assert (
                    client.post(path, json=payload).json()["error"]["code"]
                    == "overloaded"
                )
            start = time.monotonic()
            while True:
                response = client.post(path, json=payload)
                if response.status_code == 200:
                    break
                assert response.status_code == 503 and time.monotonic() - start < 0.8
                time.sleep(0.01)
            print(
                "Successful follow-up after disconnect (ms)",
                round((time.monotonic() - start) * 1000, 2),
            )


if __name__ == "__main__":
    main()
