"""Counts of what happens on the server, by day. Only numbers, so they say nothing about anyone."""

import logging
from datetime import UTC, date, datetime, timedelta

import redis

from app.platform.store import get_redis

log = logging.getLogger("examready")
KEEP = 40 * 86400
NAMES = ("signups", "ai_requests", "ai_failures", "files_failed", "jobs_failed", "server_errors")


def _key(day: date) -> str:
    return f"counts:{day.isoformat()}"


def add(name: str) -> None:
    """Never stops the work that it counts."""
    key = _key(datetime.now(UTC).date())
    try:
        with get_redis().pipeline() as pipe:
            pipe.hincrby(key, name, 1)
            pipe.expire(key, KEEP)
            pipe.execute()
    except redis.RedisError:
        log.warning("Could not count %s", name)


def last_days(number: int) -> list[tuple[date, dict[str, int]]]:
    """Newest first."""
    today = datetime.now(UTC).date()
    days = [today - timedelta(days=i) for i in range(number)]
    with get_redis().pipeline() as pipe:
        for day in days:
            pipe.hgetall(_key(day))
        rows = pipe.execute()
    return [
        (day, {n: int(row.get(n.encode(), 0)) for n in NAMES})
        for day, row in zip(days, rows, strict=True)
    ]
