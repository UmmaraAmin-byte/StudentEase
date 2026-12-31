import hashlib
from functools import lru_cache

import redis

from app.config import get_settings
from app.errors import AppError


@lru_cache
def get_redis() -> redis.Redis:
    return redis.Redis.from_url(get_settings().redis_url, socket_timeout=2)


def limit(action: str, subject: str, allowed: int) -> None:
    """Count one attempt and refuse it once the window is full."""
    key = f"rate:{action}:{hashlib.sha256(subject.encode()).hexdigest()}"
    window = get_settings().rate_window_seconds
    with get_redis().pipeline() as pipe:
        pipe.set(key, 0, ex=window, nx=True)
        pipe.incr(key)
        count = pipe.execute()[1]
    if count > allowed:
        raise AppError(429, "too_many_attempts", "Too many attempts. Try again in 15 minutes.")
