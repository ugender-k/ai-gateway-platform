"""One controller per configured deployment per event loop."""

import asyncio
import time
from collections import deque
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from .config import Settings
from .contracts import Failure


class Admission:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.slots = asyncio.BoundedSemaphore(settings.max_active)
        self.tasks: set[asyncio.Task[None]] = set()
        self.active = 0
        self.draining = False
        self.breaker = Breaker(settings)
        self.budget = RetryBudget(settings.retry_budget)

    @asynccontextmanager
    async def enter(self) -> AsyncIterator[None]:
        task = asyncio.current_task()
        assert task is not None
        if self.draining:
            raise Failure(503, "draining")
        if len(self.tasks) >= self.settings.max_active + self.settings.max_pending:
            raise Failure(503, "overloaded")
        self.tasks.add(task)
        try:
            async with self.slots:
                if self.draining:
                    raise Failure(503, "draining")
                self.active += 1
                try:
                    yield
                finally:
                    self.active -= 1
        finally:
            self.tasks.discard(task)

    async def drain(self) -> None:
        self.draining = True
        if self.tasks:
            _, pending = await asyncio.wait(
                list(self.tasks), timeout=self.settings.drain_seconds
            )
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)


class Breaker:
    """Ignore completions that belong to an older open/closed generation."""

    def __init__(self, settings: Settings, clock: Callable[[], float] = time.monotonic):
        self.settings = settings
        self.clock = clock
        self.failures = 0
        self.generation = 0
        self.until: float | None = None
        self.probing = False

    def start(self) -> int:
        if self.until is not None:
            if self.probing or self.clock() < self.until:
                raise Failure(503, "circuit_open")
            self.probing = True
        return self.generation

    def finish(self, generation: int, success: bool | None) -> None:
        if generation != self.generation:
            return
        if success is None:
            self.probing = False
            return
        if success:
            self.failures = 0
            if self.probing:
                self.generation += 1
                self.until = None
                self.probing = False
            return
        self.failures += 1
        if self.probing or self.failures >= self.settings.breaker_threshold:
            self.probing = False
            self.until = self.clock() + self.settings.breaker_cooldown
            self.generation += 1


class RetryBudget:
    """Rolling 60-second cap shared across requests in this worker."""

    def __init__(self, limit: int):
        self.limit = limit
        self.used: deque[float] = deque()

    def take(self, now: float) -> bool:
        while self.used and self.used[0] <= now - 60:
            self.used.popleft()
        if len(self.used) >= self.limit:
            return False
        self.used.append(now)
        return True
