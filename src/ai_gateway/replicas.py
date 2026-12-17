"""Opt-in replica selection inside the existing single-model permission boundary."""

import time
from collections.abc import Callable
from dataclasses import dataclass, replace

from opentelemetry import trace

from .contracts import Chat, Failure
from .control import Admission
from .providers import Provider
from .routing import Candidate, Policy, RequestFacts, select


@dataclass(frozen=True)
class Replica:
    model: str
    revision: str
    provider: Provider
    gate: Admission


class ReplicaPool:
    def __init__(
        self,
        policy: Policy,
        replicas: dict[str, Replica],
        snapshot: Callable[[Chat], tuple[Candidate, ...]],
        clock: Callable[[], float] = time.time,
    ):
        self.policy = policy
        self.replicas = dict(replicas)
        self.snapshot = snapshot
        self.clock = clock

    def choose(
        self, chat: Chat, model: str, remaining: int, deadline_ms: float
    ) -> tuple[str, Replica]:
        now = self.clock()
        possible = []
        for item in self.snapshot(chat):
            replica = self.replicas.get(item.deployment)
            if (
                replica is None
                or item.model != model
                or replica.model != model
                or item.revision != replica.revision
            ):
                continue
            gate = replica.gate
            breaker = gate.breaker
            unavailable = (
                gate.draining
                or breaker.probing
                or (breaker.until is not None and breaker.clock() < breaker.until)
            )
            free = min(item.free, gate.settings.max_active - len(gate.tasks))
            possible.append(
                replace(item, free=free, healthy=item.healthy and not unavailable)
            )
        if deadline_ms <= 0:
            raise Failure(504, "deadline_expired")
        policy = replace(
            self.policy, max_latency_ms=min(self.policy.max_latency_ms, deadline_ms)
        )
        facts = RequestFacts(now, chat.max_tokens, remaining, model, chat.stream)
        decision = select(policy, facts, tuple(possible))
        for deployment, reason in decision.exclusions.items():
            trace.get_current_span().add_event(
                "route.excluded", {"deployment.id": deployment, "reason": reason}
            )
        if decision.selected is None:
            raise Failure(503, "no_feasible_deployment")
        return decision.selected, self.replicas[decision.selected]
