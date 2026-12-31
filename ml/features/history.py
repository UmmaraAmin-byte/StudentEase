"""The model's inputs. Training and the live service both use this code, so an input can never
mean one thing in training and another in the app.

Every input is counted from answers given before the question being predicted.
"""

import math
from collections import deque
from collections.abc import Hashable
from dataclasses import dataclass, field

LEVELS = ("easy", "medium", "difficult")
RECENT = 5
DAY = 86_400.0
FEATURES = (
    "attempts",
    "correct",
    "incorrect",
    "success_rate",
    "recent_rate",
    "overall_answers",
    "overall_rate",
    "slowness",
    "level",
    "gap_days",
    "is_new_topic",
)


def _rate(right: float, count: float) -> float:
    """Smoothed, so one lucky answer does not mean 100%."""
    return (right + 1) / (count + 2)


@dataclass
class _Topic:
    count: int = 0
    right: int = 0
    recent: deque[bool] = field(default_factory=lambda: deque(maxlen=RECENT))
    last_at: float = 0.0
    slowness: float = 0.0
    timed: int = 0


@dataclass
class _Pace:
    """The usual time of this student for one question format, as a mean of logarithms."""

    count: int = 0
    total: float = 0.0


class History:
    """What one student has answered so far."""

    def __init__(self) -> None:
        self.count = 0
        self.right = 0
        self.topics: dict[Hashable, _Topic] = {}
        self.paces: dict[Hashable, _Pace] = {}

    def add(
        self, topic: Hashable, right: bool, seconds: float | None, kind: Hashable, at: float
    ) -> None:
        """`at` is a Unix time in seconds. `kind` is the question format."""
        t = self.topics.setdefault(topic, _Topic())
        t.count += 1
        t.right += right
        t.recent.append(right)
        t.last_at = max(t.last_at, at)
        self.count += 1
        self.right += right
        if seconds and seconds > 0:
            pace = self.paces.setdefault(kind, _Pace())
            log = math.log(min(max(seconds, 1.0), 3600.0))
            if pace.count >= RECENT:
                # How much slower or faster than this student's own usual time.
                difference = min(max(log - pace.total / pace.count, -2.0), 2.0)
                t.slowness += difference
                t.timed += 1
            pace.count += 1
            pace.total += log

    def inputs(self, topic: Hashable, level: int, at: float) -> list[float]:
        """The numbers for one question, in the order of FEATURES. `level` counts from 0."""
        t = self.topics.get(topic) or _Topic()
        overall = _rate(self.right, self.count)
        return [
            math.log1p(t.count),
            math.log1p(t.right),
            math.log1p(t.count - t.right),
            _rate(t.right, t.count) if t.count else overall,
            _rate(sum(t.recent), len(t.recent)) if t.count else overall,
            math.log1p(self.count),
            overall,
            t.slowness / t.timed if t.timed else 0.0,
            float(level),
            math.log1p(max(0.0, at - t.last_at) / DAY) if t.count else 0.0,
            0.0 if t.count else 1.0,
        ]
