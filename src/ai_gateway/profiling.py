"""Offline summaries from observations in a fixed deployment and workload stratum."""

from dataclasses import dataclass
from math import isfinite, sqrt
from statistics import fmean

from .routing import Evidence


@dataclass(frozen=True)
class Observation:
    valid: bool
    correct: bool
    latency_ms: float
    gpu_ms: float

    def __post_init__(self) -> None:
        if self.correct and not self.valid:
            raise ValueError("invalid completion cannot score")
        if not all(isfinite(v) and v >= 0 for v in (self.latency_ms, self.gpu_ms)):
            raise ValueError("invalid measurement")


def wilson_lower(successes: int, n: int) -> float:
    if not n or not successes:
        return 0.0
    z = 1.96
    rate = successes / n
    return (
        rate + z * z / (2 * n) - z * sqrt(rate * (1 - rate) / n + z * z / (4 * n * n))
    ) / (1 + z * z / n)


def summarize(
    rows: list[Observation], revision: str, measured_at: float
) -> Evidence | None:
    # For IID observations, max covers population P95 with probability >=1-.95**n.
    if len(rows) < 59:
        return None
    valid = sum(r.valid for r in rows)
    if not valid:
        return None
    return Evidence(
        len(rows),
        measured_at,
        fmean(r.gpu_ms for r in rows),
        wilson_lower(sum(r.correct for r in rows), valid),
        wilson_lower(valid, len(rows)),
        max(r.latency_ms for r in rows),
        revision,
    )


def mixture_probability(cheap: float, strong: float, target: float) -> float | None:
    if not all(isfinite(x) and x >= 0 for x in (cheap, strong, target)):
        return None
    if not cheap <= target <= strong or cheap == strong:
        return None
    return (target - cheap) / (strong - cheap)
