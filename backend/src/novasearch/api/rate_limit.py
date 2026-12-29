"""Token-bucket rate limiting, shared by every API process through Redis."""

import math
from dataclasses import dataclass

import structlog
from fastapi import HTTPException, Request
from redis.asyncio import Redis
from redis.exceptions import RedisError

from novasearch.metrics import RATE_LIMIT_DECISIONS

log = structlog.get_logger(__name__)

# Runs atomically inside Redis and uses the Redis clock, so API servers need no clock sync.
_BUCKET_SCRIPT = """
local rate, burst = tonumber(ARGV[1]), tonumber(ARGV[2])
local time = redis.call('TIME')
local now = tonumber(time[1]) + tonumber(time[2]) / 1e6
local bucket = redis.call('HMGET', KEYS[1], 'tokens', 'at')
local tokens = tonumber(bucket[1]) or burst
local at = tonumber(bucket[2]) or now
tokens = math.min(burst, tokens + math.max(0, now - at) * rate)
local allowed = 0
local wait_ms = 0
if tokens >= 1 then
  allowed = 1
  tokens = tokens - 1
else
  wait_ms = math.ceil((1 - tokens) / rate * 1000)
end
redis.call('HSET', KEYS[1], 'tokens', string.format('%.6f', tokens),
           'at', string.format('%.6f', now))
redis.call('PEXPIRE', KEYS[1], math.ceil(burst / rate * 1000) + 1000)
return {allowed, wait_ms}
"""


@dataclass(frozen=True, slots=True)
class Decision:
    allowed: bool
    retry_after_seconds: int = 0


class RateLimiter:
    def __init__(self, redis: Redis, *, rate_per_second: float, burst: int) -> None:
        self._rate = rate_per_second
        self._burst = burst
        self._script = redis.register_script(_BUCKET_SCRIPT)

    async def check(self, client: str) -> Decision:
        """Take one token. If Redis is down the request passes: search outlives its cache."""
        try:
            allowed, wait_ms = await self._script(
                keys=[f"nova:ratelimit:{client}"], args=[self._rate, self._burst]
            )
        except (RedisError, OSError) as error:
            RATE_LIMIT_DECISIONS.labels("unavailable").inc()
            log.warning("rate_limiter_unavailable", error=type(error).__name__)
            return Decision(allowed=True)
        RATE_LIMIT_DECISIONS.labels("allowed" if allowed else "rejected").inc()
        return Decision(bool(allowed), math.ceil(wait_ms / 1000))


async def enforce_rate_limit(request: Request) -> None:
    """Dependency for API routes.

    ``request.client`` is the TCP peer unless Uvicorn is told to trust a proxy with
    FORWARDED_ALLOW_IPS. We never read X-Forwarded-For here, because any client can forge it.
    """
    limiter: RateLimiter = request.app.state.rate_limiter
    decision = await limiter.check(request.client.host if request.client else "unknown")
    if not decision.allowed:
        raise HTTPException(
            429,
            "Too many requests.",
            headers={"Retry-After": str(decision.retry_after_seconds)},
        )
