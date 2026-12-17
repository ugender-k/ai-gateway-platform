"""Exercise the Lua protocol against an isolated, nonpersistent loopback Redis."""

import os
import secrets
import socket
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from uuid import uuid4

from ai_gateway.quota import Quota, keys, release


@contextmanager
def isolated():
    with tempfile.TemporaryDirectory() as directory:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = str(sock.getsockname()[1])
        password = secrets.token_hex(32)
        config = os.path.join(directory, "redis.conf")
        with open(config, "w") as f:
            f.write(
                f'bind 127.0.0.1\nport {port}\nsave ""\nappendonly no\nrequirepass {password}\n'
            )

        def cli(*args):
            return subprocess.check_output(
                ["redis-cli", "-e", "--raw", "-h", "127.0.0.1", "-p", port, *args],
                env={"PATH": os.environ["PATH"], "REDISCLI_AUTH": password},
                text=True,
                timeout=5,
                stderr=subprocess.DEVNULL,
            ).strip()

        server = subprocess.Popen(
            ["redis-server", config], cwd=directory, stdout=subprocess.DEVNULL
        )
        try:
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError("isolated redis startup failed")
                try:
                    if cli("PING") == "PONG":
                        break
                except subprocess.CalledProcessError:
                    time.sleep(0.03)
            else:
                raise TimeoutError
            yield cli, port, password
        finally:
            if server.poll() is None:
                server.terminate()
                server.wait(5)


def main():
    with isolated() as (cli, _, __):
        check(cli)


def check(cli):
    tenant = uuid4()
    q = Quota(100, 1000, 3)
    attempts = [uuid4() for _ in range(20)]
    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(
            pool.map(lambda x: cli(*q.command(tenant, x, 10, 30000)), attempts)
        )
    assert results.count("allowed") == 3 and results.count("concurrency") == 17
    winner = attempts[results.index("allowed")]
    assert cli(*q.command(tenant, winner, 10, 30000)) == "duplicate"
    assert cli(*q.command(uuid4(), winner, 10, 30000)) == "allowed"
    assert cli(*release(tenant, winner)) == "1"
    assert cli(*release(tenant, winner)) == "0"
    before = cli("HGETALL", keys(tenant)[0])
    assert cli(*q.command(tenant, uuid4(), 1001, 30000)) == "tokens"
    assert cli("HGETALL", keys(tenant)[0]) == before
    assert cli(*q.command(tenant, uuid4(), 1, 50)) == "allowed"
    time.sleep(0.1)
    assert cli(*q.command(tenant, uuid4(), 1, 30000)) == "allowed"
    assert cli("ZCARD", keys(tenant)[1]) == "3"
    tenant = uuid4()
    q = Quota(1, 10, 2)
    assert cli(*q.command(tenant, uuid4(), 1, 1000)) == "allowed"
    assert cli(*q.command(tenant, uuid4(), 1, 1000)) == "requests"
    cli("HINCRBY", keys(tenant)[0], "at", "-60000")
    assert cli(*q.command(tenant, uuid4(), 1, 1000)) == "allowed"
    print(
        "Redis passed: 3 admitted, 17 rejected, duplicate, isolation, release, expiry and refill"
    )


if __name__ == "__main__":
    main()
