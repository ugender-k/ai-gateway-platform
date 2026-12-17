import asyncio

import pytest

from ai_gateway.config import Settings
from ai_gateway.contracts import Failure
from ai_gateway.control import Admission, Breaker, RetryBudget


@pytest.fixture
def anyio_backend():
    return "asyncio"


def test_rolling_budget():
    budget = RetryBudget(2)
    assert budget.take(0) and budget.take(1)
    assert not budget.take(59.99)
    assert budget.take(60) and not budget.take(60)


def test_half_open_one_probe_and_stale_completion():
    now = 0
    circuit = Breaker(
        Settings(key="fixture", breaker_threshold=2, breaker_cooldown=5), lambda: now
    )
    old = circuit.start()
    for _ in range(2):
        circuit.finish(circuit.start(), False)
    circuit.finish(old, True)
    with pytest.raises(Failure):
        circuit.start()
    now = 5
    probe = circuit.start()
    with pytest.raises(Failure):
        circuit.start()
    circuit.finish(probe, False)
    with pytest.raises(Failure):
        circuit.start()
    now = 10
    circuit.finish(circuit.start(), None)
    circuit.finish(circuit.start(), True)
    assert circuit.until is None and circuit.failures == 0
    circuit.finish(circuit.start(), True)


@pytest.mark.anyio
@pytest.mark.parametrize("force", [True, False])
async def test_drain(force):
    gate = Admission(Settings(key="fixture", max_active=1, drain_seconds=0.1))
    release = asyncio.Event()

    async def occupy():
        async with gate.enter():
            await release.wait()

    active = asyncio.create_task(occupy())
    queued = asyncio.create_task(occupy())
    await asyncio.sleep(0)
    assert gate.active == 1 and len(gate.tasks) == 2
    shutdown = asyncio.create_task(gate.drain())
    await asyncio.sleep(0)
    with pytest.raises(Failure) as exc:
        await occupy()
    assert exc.value.code == "draining"
    if not force:
        release.set()
    await asyncio.wait_for(shutdown, 1)
    results = await asyncio.gather(active, queued, return_exceptions=True)
    if force:
        assert active.cancelled() and queued.cancelled()
    else:
        assert results[0] is None and isinstance(results[1], Failure)
    assert not gate.tasks and gate.active == 0
