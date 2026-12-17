"""Atomic, tenant-local admission script. Caller supplies authenticated policy only."""

from dataclasses import dataclass
from uuid import UUID

# Credits use 60,000 ticks per unit. An RPM of N earns N ticks per millisecond.
ACQUIRE = """
local rpm, tpm, slots, cost, ttl = tonumber(ARGV[1]), tonumber(ARGV[2]),
    tonumber(ARGV[3]), tonumber(ARGV[4]), tonumber(ARGV[5])
local id = ARGV[6]
local time = redis.call('TIME')
local now = time[1] * 1000 + math.floor(time[2] / 1000)
redis.call('ZREMRANGEBYSCORE', KEYS[2], '-inf', now)
if redis.call('ZSCORE', KEYS[2], id) then return 'duplicate' end
if redis.call('ZCARD', KEYS[2]) >= slots then return 'concurrency' end
local state = redis.call('HMGET', KEYS[1], 'at', 'r', 't')
local at = tonumber(state[1]) or now
local elapsed = math.min(60000, math.max(0, now - at))
local function refill(balance, rate)
    local cap = rate * 60000
    return math.min(cap, (tonumber(balance) or cap) + elapsed * rate)
end
local r = refill(state[2], rpm)
local t = refill(state[3], tpm)
if r < 60000 then return 'requests' end
if t < cost * 60000 then return 'tokens' end
redis.call('HSET', KEYS[1], 'at', math.max(at,now),
           'r', r-60000, 't', t-cost*60000)
redis.call('PEXPIRE', KEYS[1], 120000)
redis.call('ZADD', KEYS[2], now+ttl, id)
local latest = redis.call('ZREVRANGE', KEYS[2], 0, 0, 'WITHSCORES')
redis.call('PEXPIREAT', KEYS[2], latest[2])
return 'allowed'
"""


@dataclass(frozen=True)
class Quota:
    rpm: int
    tpm: int
    slots: int

    def command(
        self, tenant: UUID, attempt: UUID, tokens: int, ttl_ms: int
    ) -> list[str]:
        """One fresh attempt ID per admission. Never replay an uncertain result."""
        values = (self.rpm, self.tpm, self.slots, tokens, ttl_ms)
        if any(type(x) is not int or not 1 <= x <= 1_000_000_000 for x in values):
            raise ValueError("invalid quota parameter")
        return ["EVAL", ACQUIRE, "2", *keys(tenant), *map(str, values), attempt.hex]


def keys(tenant: UUID) -> tuple[str, str]:
    tag = f"gateway:{{{tenant.hex}}}"
    return tag + ":buckets", tag + ":leases"


def release(tenant: UUID, attempt: UUID) -> list[str]:
    """Release only concurrency. A completed request does not refund the rate debit."""
    return ["ZREM", keys(tenant)[1], attempt.hex]
