"""A clock that can be set to a day in the past, so that the real code makes a month of history.

Only the demo command uses it. It changes the time of its own process and nothing else.
"""

import datetime as real
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import event

from app.db.models import Record


class Clock:
    def __init__(self, zone: str) -> None:
        self.zone = ZoneInfo(zone)
        self.today = real.datetime.now(self.zone).date()
        self.now = real.datetime.now(real.UTC)

    def set(self, day: int, hour: int, minute: int = 0) -> None:
        """`day` counts from today: -3 is three days ago."""
        date = self.today + real.timedelta(days=day)
        at = real.datetime.combine(date, real.time(hour, minute), self.zone)
        self.now = at.astimezone(real.UTC)

    def forward(self, seconds: float) -> None:
        self.now += real.timedelta(seconds=seconds)

    def back_to_now(self) -> None:
        self.now = real.datetime.now(real.UTC)


@contextmanager
def running(clock: Clock) -> Iterator[None]:
    """While this is open, `datetime.now()` in the app and the date of each new row follow it."""

    class Shifted(real.datetime):
        @classmethod
        def now(cls, tz: real.tzinfo | None = None) -> Any:
            return clock.now.astimezone(tz)

    def date_row(_mapper: object, _connection: object, row: Record) -> None:
        if row.created_at is None:
            row.created_at = clock.now

    changed = [
        module
        for name, module in list(sys.modules.items())
        if name.startswith("app.")
        and not name.startswith(("app.demo", "app.platform"))
        and getattr(module, "datetime", None) is real.datetime
    ]
    for module in changed:
        module.datetime = Shifted  # type: ignore[attr-defined]
    event.listen(Record, "before_insert", date_row, propagate=True)
    try:
        yield
    finally:
        event.remove(Record, "before_insert", date_row)
        for module in changed:
            module.datetime = real.datetime  # type: ignore[attr-defined]
