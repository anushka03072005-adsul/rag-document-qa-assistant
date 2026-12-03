"""Fixed-window rate limiting in Redis.

Each (key, window) gets a counter that Redis expires automatically:
INCR rl:<key>:<window number>; over the limit -> HTTP 429 with Retry-After.
Redis is shared by every API process, so the limit holds however many API
containers run. If Redis is down the limit is skipped (fail open), because
refusing every request would be worse than briefly not limiting them.
"""

from __future__ import annotations

import logging
from functools import lru_cache
from time import time as _now  # module-level so tests can pin the clock

from fastapi import HTTPException, status
from redis import Redis, RedisError

from app.core.config import get_settings

log = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _redis() -> Redis:
    return Redis.from_url(get_settings().redis_url, socket_connect_timeout=1, socket_timeout=1)


def check(key: str, limit: int, window_s: int) -> None:
    """Count one request for `key`; raise 429 if it is over `limit` in this window."""
    if not get_settings().rate_limit_enabled:
        return
    now = _now()
    bucket = f"rl:{key}:{int(now // window_s)}"
    try:
        pipe = _redis().pipeline()
        pipe.incr(bucket)
        pipe.expire(bucket, window_s + 1)
        count = pipe.execute()[0]
    except RedisError:
        log.warning("rate limiter unavailable (Redis error); allowing request")
        return
    if count > limit:
        retry_after = max(1, int(window_s - now % window_s) + 1)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many requests. Please wait {retry_after} s and try again.",
            headers={"Retry-After": str(retry_after)},
        )
