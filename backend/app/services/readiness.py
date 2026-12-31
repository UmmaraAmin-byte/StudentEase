"""How ready the student is for the exam, as one number with its range.

R = 100 · Σ(share · mastery) / Σ(share), over the topics with enough answers. If those cover less
than 60% of the exam, there is no number: only a range, and what is missing.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Readiness, Topic
from app.services import mastery, planning

FORMULA = 1
FEWEST_COVERED = 0.6


@dataclass
class Part:
    topic: Topic
    share: float
    probability: float | None
    points: float | None


@dataclass
class Report:
    score: float | None
    low: float
    high: float
    coverage: float
    parts: list[Part]
    missing: list[Topic]  # not enough answers yet, the largest share of the exam first


def calculate(views: Sequence[mastery.View]) -> Report | None:
    """None if the course has no topics."""
    facts = [
        planning.Fact(
            v.topic.id, v.topic.name, v.topic.parent_id, v.topic.exam_weight, None, 0, True
        )
        for v in views
    ]
    share = {t: s for t, s in planning.shares(facts).items() if s} if facts else {}
    if not share:
        return None
    by_id = {v.topic.id: v for v in views}
    known = {t: s for t, s in share.items() if by_id[t].enough}
    coverage = sum(known.values())
    missing = sorted((t for t in share if t not in known), key=lambda t: -share[t])

    def average(value: str, over: dict[uuid.UUID, float], unknown: float) -> float:
        total = sum(
            s * (getattr(by_id[t].now, value) if by_id[t].enough else unknown)
            for t, s in over.items()
        )
        return 100 * total / sum(over.values())

    enough = coverage >= FEWEST_COVERED
    over = known if enough else share
    return Report(
        score=average("probability", known, 0) if enough else None,
        # Nothing is known about a topic without answers, so it can be anything.
        low=average("low", over, 0.0),
        high=average("high", over, 1.0),
        coverage=min(1.0, coverage),
        parts=[
            Part(
                by_id[t].topic,
                s,
                by_id[t].now.probability if t in known else None,  # type: ignore[union-attr]
                100 * s * by_id[t].now.probability / coverage  # type: ignore[union-attr]
                if t in known and enough
                else None,
            )
            for t, s in sorted(share.items(), key=lambda x: -x[1])
        ],
        missing=[by_id[t].topic for t in missing],
    )


def save(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> Report | None:
    report = calculate(mastery.read(db, user_id, course_id))
    if report:
        db.add(
            Readiness(
                user_id=user_id,
                course_id=course_id,
                score=report.score,
                low=report.low,
                high=report.high,
                coverage=report.coverage,
                formula_version=FORMULA,
            )
        )
        db.flush()
    return report


def history(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> Sequence[Readiness]:
    rows = db.scalars(
        select(Readiness)
        .where(Readiness.user_id == user_id, Readiness.course_id == course_id)
        .order_by(Readiness.created_at.desc())
        .limit(200)
    ).all()
    return rows[::-1]
