"""The prediction model learns from answers of the students who allow it.

Every training starts from the tested model and takes all answers that are shared at that time, so
answers that were taken back are forgotten by the next one. The service trains and compares. The
result is used only if it is better for students that the training did not see.
"""

import logging
import secrets
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Consent, Purpose, TrainingInteraction, TrainingRun, TrainingStatus
from app.errors import AppError
from app.services import mastery

# In a test with real university students, classes of 10 were mostly too small to prove a gain, and
# every class of 30 did (ml/reports/learning.md).
FEWEST_STUDENTS = 20
FEWEST_ANSWERS = 500
FEWEST_EACH = 5  # a student with fewer answers teaches nothing about how answers follow each other
MOST_ANSWERS = 40_000  # the time of a training grows with them
NEW_SHARE = 0.1  # train again after so many more answers, as a share of the last time
TIMEOUT = 900
SHOWN = 10
PRACTICE_KEPT = 5
log = logging.getLogger("examready")


@dataclass
class Shared:
    students: int
    answers: int

    @property
    def enough(self) -> bool:
        return self.students >= FEWEST_STUDENTS and self.answers >= FEWEST_ANSWERS


def _sizes() -> Any:
    count = func.count().label("answers")
    return (
        select(TrainingInteraction.student_key, count)
        .group_by(TrainingInteraction.student_key)
        .having(count >= FEWEST_EACH)
        .subquery()
    )


def shared(db: Session) -> Shared:
    sizes = _sizes()
    row = db.execute(select(func.count(), func.coalesce(func.sum(sizes.c.answers), 0))).one()
    return Shared(int(row[0]), min(int(row[1]), MOST_ANSWERS))


def own_answers(db: Session, user_id: uuid.UUID) -> int:
    keys = select(Consent.id).where(
        Consent.user_id == user_id, Consent.purpose == Purpose.model_training
    )
    query = select(func.count()).where(TrainingInteraction.student_key.in_(keys))
    return db.scalar(query) or 0


def runs(db: Session, practice: bool, count: int = SHOWN) -> Sequence[TrainingRun]:
    return db.scalars(
        select(TrainingRun)
        .where(TrainingRun.practice.is_(practice))
        .order_by(TrainingRun.created_at.desc())
        .limit(count)
    ).all()


def _last(db: Session) -> TrainingRun | None:
    """The last one that came to an end."""
    done = (r for r in runs(db, practice=False) if r.status == TrainingStatus.finished)
    return next(done, None)


def _is_due(now: Shared, last: TrainingRun | None, fingerprint: str) -> bool:
    if not now.enough:
        # What was learned from answers that were taken back is not used any longer.
        return last is not None and last.used
    if last is None or last.base_fingerprint != fingerprint or now.students < last.students:
        return True
    return now.answers < last.answers or now.answers >= last.answers * (1 + NEW_SHARE)


def _begin(db: Session, practice: bool, students: int, answers: int) -> TrainingRun | None:
    """None if another one is running."""
    late = datetime.now(UTC) - timedelta(seconds=2 * TIMEOUT)
    db.execute(
        update(TrainingRun)
        .where(TrainingRun.status == TrainingStatus.running, TrainingRun.created_at < late)
        .values(status=TrainingStatus.failed)
    )
    base = mastery.base_model()
    run = TrainingRun(
        practice=practice,
        status=TrainingStatus.running,
        base=base.name,
        base_fingerprint=base.fingerprint,
        students=students,
        answers=answers,
        used=False,
    )
    db.add(run)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return None
    return run


def _finish(run: TrainingRun, result: dict[str, Any]) -> None:
    run.trees = str(result.pop("trees"))
    run.students, run.answers = int(result["students"]), int(result["answers"])
    run.result = result
    run.status, run.finished_at = TrainingStatus.finished, datetime.now(UTC)


def _fail(db: Session, run: TrainingRun) -> None:
    db.rollback()
    run.status, run.finished_at = TrainingStatus.failed, datetime.now(UTC)
    db.commit()


def _answers(db: Session) -> list[list[dict[str, Any]]]:
    """By student, in the order of their answers. The service gets no key of a student."""
    sizes = _sizes()
    rows = db.execute(
        select(TrainingInteraction)
        .join(sizes, sizes.c.student_key == TrainingInteraction.student_key)
        .order_by(TrainingInteraction.student_key, TrainingInteraction.position)
        .limit(MOST_ANSWERS)
    ).scalars()
    students: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for r in rows:
        students.setdefault(r.student_key, []).append(
            {
                "topic": r.topic_key,
                "right": r.is_correct,
                "level": r.level,
                "kind": r.type,
                "seconds": r.seconds,
                "days_before": r.days_before,
            }
        )
    return list(students.values())


def train_if_due(db: Session) -> bool:
    """Returns True if the students now need new estimates."""
    now, last = shared(db), _last(db)
    if not now.enough and not (last and last.used):
        return False
    base = mastery.base_model()
    if not _is_due(now, last, base.fingerprint):
        return False
    before = mastery.learned(db, base)
    run = _begin(db, False, now.students, now.answers)
    if run is None:
        return False
    if not now.enough:
        run.status, run.finished_at = TrainingStatus.finished, datetime.now(UTC)
        db.commit()
        return before is not None
    try:
        result = mastery.call("POST", "/learn", {"students": _answers(db)}, TIMEOUT)
        _finish(run, result)
        run.used = bool(result["better"])
        db.commit()
    except Exception:
        _fail(db, run)
        raise
    log.warning("Trained on %d students, used: %s", run.students, run.used)
    return run.used or before is not None


def sharing_changed(db: Session, user_id: uuid.UUID) -> None:
    """Earlier answers count at once, and answers that were taken back are soon forgotten."""
    from app.workers import tasks

    mastery.share_for_training(db, user_id)
    db.commit()
    try:
        tasks.check_training.delay()
    except tasks.QUEUE_ERRORS:
        log.exception("The job queue is not reachable")  # the hourly check does it


# --- A made-up class -------------------------------------------------------------------


def start_practice(db: Session, students: int) -> TrainingRun:
    """Shows the training to anyone who wants to see it. Its result is never used."""
    from app.workers import tasks

    old = [r.id for r in runs(db, practice=True, count=100)[PRACTICE_KEPT - 1 :]]
    for run_id in old:
        db.delete(db.get_one(TrainingRun, run_id))
    try:
        run = _begin(db, True, students, 0)
    except mastery.PredictionUnavailable as error:
        raise AppError(503, "no_predictions", "The prediction service does not answer") from error
    if run is None:
        raise AppError(409, "is_running", "A training is running already")
    try:
        tasks.practice_training.delay(str(run.id))
    except tasks.QUEUE_ERRORS as error:
        _fail(db, run)
        raise AppError(503, "no_queue", "The training could not start. Try again.") from error
    db.refresh(run)
    return run


def practise(db: Session, run_id: uuid.UUID) -> None:
    run = db.get(TrainingRun, run_id)
    if run is None or run.status != TrainingStatus.running:
        return
    body = {"students": run.students, "seed": secrets.randbelow(1_000_000)}
    try:
        _finish(run, mastery.call("POST", "/learn/practice", body, TIMEOUT))
        run.trees = None
        db.commit()
    except Exception:
        _fail(db, run)
        raise


def real_test() -> dict[str, object]:
    """How the same training did on real university students."""
    return mastery.call("GET", "/learn/test")
