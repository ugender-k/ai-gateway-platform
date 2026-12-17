"""Pure, versioned routing decisions. Only pre-dispatch inputs enter the scan."""

from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Evidence:
    samples: int
    measured_at: float
    gpu_ms: float
    quality_lower: float
    reliability_lower: float
    p95_upper_ms: float
    revision: str

    def __post_init__(self) -> None:
        if (
            not self.revision
            or self.samples < 1
            or not all(
                isfinite(v) and v >= 0
                for v in (self.measured_at, self.gpu_ms, self.p95_upper_ms)
            )
            or not 0 <= self.quality_lower <= 1
            or not 0 <= self.reliability_lower <= 1
        ):
            raise ValueError("invalid profile")


@dataclass(frozen=True)
class Candidate:
    deployment: str
    model: str
    revision: str
    context: int
    input_tokens: int
    health_at: float
    free: int
    evidence: Evidence | None
    healthy: bool = True
    permitted: bool = True
    private: bool = True
    streaming: bool = True


@dataclass(frozen=True)
class Policy:
    version: str
    min_samples: int
    min_quality: float
    min_reliability: float
    max_latency_ms: float
    profile_ttl: float
    health_ttl: float

    def __post_init__(self) -> None:
        if (
            not self.version
            or self.min_samples < 1
            or not 0 <= self.min_quality <= 1
            or not 0 <= self.min_reliability <= 1
            or not all(
                isfinite(v) and v > 0
                for v in (self.max_latency_ms, self.profile_ttl, self.health_ttl)
            )
        ):
            raise ValueError("invalid policy")


@dataclass(frozen=True)
class RequestFacts:
    now: float
    max_tokens: int
    remaining: int
    pin: str | None = None
    stream: bool = False
    private: bool = True


@dataclass(frozen=True)
class Decision:
    version: str
    selected: str | None
    eligible: tuple[str, ...]
    exclusions: dict[str, str]


def reject(p: Policy, x: RequestFacts, d: Candidate) -> str | None:
    if not d.permitted:
        return "unauthorized"
    if x.pin is not None and x.pin != d.model:
        return "pin"
    if x.stream and not d.streaming:
        return "capability"
    if x.private and not d.private:
        return "privacy"
    if not 0 <= d.input_tokens <= d.context - x.max_tokens:
        return "context"
    if not d.healthy or not 0 <= x.now - d.health_at <= p.health_ttl:
        return "health"
    if not d.free > 0:
        return "capacity"
    if not x.max_tokens <= x.remaining:
        return "budget"
    e = d.evidence
    if e is None or e.revision != d.revision or e.samples < p.min_samples:
        return "evidence"
    if not 0 <= x.now - e.measured_at <= p.profile_ttl:
        return "stale"
    if e.quality_lower < p.min_quality:
        return "quality"
    if e.reliability_lower < p.min_reliability:
        return "reliability"
    if e.p95_upper_ms > p.max_latency_ms:
        return "latency"
    return None


def select(p: Policy, x: RequestFacts, candidates: tuple[Candidate, ...]) -> Decision:
    if not 1 <= x.max_tokens <= 4096 or not isfinite(x.now):
        raise ValueError("invalid request facts")
    best: tuple[float, float, str] | None = None
    excluded = {}
    eligible = []
    seen: set[str] = set()
    for d in candidates:
        if not d.deployment or d.deployment in seen:
            raise ValueError("ambiguous deployment")
        seen.add(d.deployment)
        reason = reject(p, x, d)
        if reason:
            excluded[d.deployment] = reason
            continue
        e = d.evidence
        assert e is not None
        eligible.append(d.deployment)
        rank = (e.gpu_ms, e.p95_upper_ms, d.deployment)
        if best is None or rank < best:
            best = rank
    return Decision(p.version, best[2] if best else None, tuple(eligible), excluded)
