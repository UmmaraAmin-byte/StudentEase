"""What the student knows about each topic, as predicted by the separate ML service.

The service gets topic IDs, results and times. It gets no user ID, no name and no text.
"""

import hashlib
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx
from pydantic import BaseModel, ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import (
    Answer,
    Assessment,
    AssessmentItem,
    Confidence,
    Consent,
    Course,
    MarkedBy,
    Mastery,
    MasteryHistory,
    ModelVersion,
    Purpose,
    Question,
    SampleStudent,
    Stage,
    Topic,
    TrainingInteraction,
    TrainingRun,
    TrainingStatus,
)

ENOUGH = 5  # answers on a topic. With fewer, the app says that there is not enough evidence.
WRITTEN_RIGHT = 0.6  # a written answer counts as right from this share of its marks
LONGEST_HISTORY = 20_000


class PredictionUnavailable(Exception):
    pass


# --- The student's answers -------------------------------------------------------------


@dataclass
class Result:
    question: Question
    answer: Answer
    right: bool
    test_id: uuid.UUID


def judge(question: Question, answer: Answer) -> bool | None:
    """None if the answer says nothing sure about what the student knows."""
    if answer.marks is None:
        return None
    if answer.marked_by == MarkedBy.empty:
        # A question that was never reached is not a wrong answer. One that was read is.
        return False if answer.response_ms else None
    if answer.marked_by == MarkedBy.ai:
        if answer.confidence != Confidence.high:
            return None
        return answer.marks >= WRITTEN_RIGHT * question.max_marks
    return answer.marks >= question.max_marks


def results(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> list[Result]:
    rows = db.execute(
        select(Question, Answer, AssessmentItem.assessment_id)
        .join(AssessmentItem, AssessmentItem.question_id == Question.id)
        .join(Answer, Answer.item_id == AssessmentItem.id)
        .where(Question.user_id == user_id, Question.course_id == course_id)
        .order_by(Answer.answered_at.desc())
        .limit(LONGEST_HISTORY)
    ).all()
    found = []
    for question, answer, test_id in reversed(rows):
        right = judge(question, answer)
        if right is not None:
            found.append(Result(question, answer, right, test_id))
    return found


# --- Predictions -----------------------------------------------------------------------


class _Topic(BaseModel):
    topic: uuid.UUID
    probability: float
    low: float
    high: float
    answers: int


class _Reply(BaseModel):
    model: str
    topics: list[_Topic]


class _Model(BaseModel):
    name: str
    fingerprint: str
    metrics: dict[str, float]


def call(method: str, path: str, body: object = None, timeout: float = 10) -> dict[str, object]:
    try:
        reply = httpx.request(method, get_settings().ml_url + path, json=body, timeout=timeout)
        reply.raise_for_status()
        return dict(reply.json())
    except (httpx.HTTPError, ValueError) as error:
        raise PredictionUnavailable(type(error).__name__) from error


def base_model() -> _Model:
    """The tested model that the service loaded."""
    try:
        return _Model.model_validate(call("GET", "/model"))
    except ValidationError as error:
        raise PredictionUnavailable("The answer has another form") from error


def learned(db: Session, base: _Model) -> TrainingRun | None:
    """What was learned from the students, if the last training was good enough to be used. It fits
    only the model that it started from."""
    last = db.scalar(
        select(TrainingRun)
        .where(TrainingRun.practice.is_(False), TrainingRun.status == TrainingStatus.finished)
        .order_by(TrainingRun.created_at.desc())
        .limit(1)
    )
    fits = last and last.used and last.base_fingerprint == base.fingerprint
    return last if fits else None


def _with(base: _Model, run: TrainingRun) -> _Model:
    """The tested model together with what it learned is a model of its own."""
    mark = hashlib.sha256(f"{base.fingerprint}{run.trees}".encode()).hexdigest()
    return _Model(
        name=f"{base.name}-plus-{run.students}-students",
        fingerprint=mark,
        metrics=(run.result or {})["after"],
    )


def predict(
    db: Session,
    found: Sequence[Result],
    topics: Sequence[uuid.UUID],
    at: datetime | None = None,
) -> tuple[_Model, list[_Topic]]:
    model = base_model()
    run = learned(db, model)
    body = {
        "learned": run.trees if run else None,
        "answers": [
            {
                "topic": str(r.question.topic_id),
                "right": r.right,
                "seconds": r.answer.response_ms / 1000,
                "kind": r.question.type,
                "at": r.answer.answered_at.timestamp(),
            }
            for r in found
        ],
        "topics": [str(t) for t in topics],
        "at": at.timestamp() if at else None,
    }
    try:
        reply = _Reply.model_validate(call("POST", "/predict/mastery", body))
    except ValidationError as error:
        raise PredictionUnavailable("The answer has another form") from error
    if reply.model != model.name or {t.topic for t in reply.topics} != set(topics):
        raise PredictionUnavailable("The answer does not fit the question")
    return (_with(model, run) if run else model), reply.topics


def _register(db: Session, model: _Model) -> uuid.UUID:
    db.execute(
        insert(ModelVersion)
        .values(id=uuid.uuid4(), **model.model_dump())
        .on_conflict_do_nothing(index_elements=["fingerprint"])
    )
    query = select(ModelVersion.id).where(ModelVersion.fingerprint == model.fingerprint)
    return db.scalars(query).one()


def update(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> bool:
    """Runs in the worker. Returns False if there is nothing to predict from."""
    # Two updates at once could otherwise save an older prediction last.
    course = db.scalar(
        select(Course.id)
        .where(Course.id == course_id, Course.user_id == user_id)
        .with_for_update(key_share=True)
    )
    found = results(db, user_id, course_id) if course else []
    topics = db.scalars(
        select(Topic.id).where(Topic.course_id == course_id, Topic.removed.is_(False))
    ).all()
    if not found or not topics:
        return False
    model, predictions = predict(db, found, topics)
    model_id, now = _register(db, model), datetime.now(UTC)
    before = {
        row.topic_id: row.answers_used
        for row in db.scalars(select(Mastery).where(Mastery.topic_id.in_(topics)))
    }
    for p in predictions:
        values = {
            "probability": p.probability,
            "low": p.low,
            "high": p.high,
            "answers_used": p.answers,
            "model_id": model_id,
            "predicted_at": now,
        }
        db.execute(
            insert(Mastery)
            .values(id=uuid.uuid4(), user_id=user_id, topic_id=p.topic, **values)
            .on_conflict_do_update(index_elements=["topic_id"], set_=values)
        )
        if p.answers and before.get(p.topic) != p.answers:
            db.add(MasteryHistory(user_id=user_id, topic_id=p.topic, **values))
    db.flush()
    return True


def estimated_courses(db: Session, user_id: uuid.UUID) -> Sequence[uuid.UUID]:
    return db.scalars(
        select(Topic.course_id)
        .join(Mastery, Mastery.topic_id == Topic.id)
        .where(Topic.user_id == user_id)
        .distinct()
    ).all()


@dataclass
class View:
    topic: Topic
    now: Mastery | None

    @property
    def enough(self) -> bool:
        return self.now is not None and self.now.answers_used >= ENOUGH


def read(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> list[View]:
    rows = db.execute(
        select(Topic, Mastery)
        .outerjoin(Mastery, Mastery.topic_id == Topic.id)
        .where(Topic.user_id == user_id, Topic.course_id == course_id, Topic.removed.is_(False))
        .order_by(Topic.position)
    )
    return [View(topic, now) for topic, now in rows]


def history(
    db: Session, user_id: uuid.UUID, course_id: uuid.UUID
) -> dict[uuid.UUID, list[MasteryHistory]]:
    rows = db.scalars(
        select(MasteryHistory)
        .join(Topic, Topic.id == MasteryHistory.topic_id)
        .where(MasteryHistory.user_id == user_id, Topic.course_id == course_id)
        .order_by(MasteryHistory.predicted_at)
    )
    found: dict[uuid.UUID, list[MasteryHistory]] = {}
    for row in rows:
        found.setdefault(row.topic_id, []).append(row)
    return found


def is_outdated(
    db: Session, user_id: uuid.UUID, course_id: uuid.UUID, views: Sequence[View]
) -> bool:
    """True if a finished test is newer than the predictions."""
    last = db.scalar(
        select(func.max(Assessment.stage_at)).where(
            Assessment.user_id == user_id,
            Assessment.course_id == course_id,
            Assessment.stage == Stage.finished,
        )
    )
    times = [v.now.predicted_at for v in views if v.now]
    return last is not None and bool(views) and (not times or min(times) < last)


def model_name(db: Session, views: Sequence[View]) -> str | None:
    newest = max((v.now for v in views if v.now), key=lambda m: m.predicted_at, default=None)
    model = db.get(ModelVersion, newest.model_id) if newest else None
    return model.name if model else None


# --- Answers for training --------------------------------------------------------------


def share_for_training(db: Session, user_id: uuid.UUID) -> int:
    """Copy the answers of a student who allowed it. Without permission nothing is copied.

    Only answers that have a key are used, because an estimated mark is not a fact. Invented
    students teach nothing, whatever anyone ticks in their accounts.
    """
    if db.get(SampleStudent, user_id):
        return 0
    key = db.scalar(
        select(Consent.id)
        .where(
            Consent.user_id == user_id,
            Consent.purpose == Purpose.model_training,
            Consent.withdrawn_at.is_(None),
        )
        .with_for_update()
    )
    if key is None:
        return 0
    rows = db.execute(
        select(Question, Answer)
        .join(AssessmentItem, AssessmentItem.question_id == Question.id)
        .join(Answer, Answer.item_id == AssessmentItem.id)
        .where(Answer.user_id == user_id, Answer.marked_by == MarkedBy.key)
        .order_by(Answer.answered_at)
    ).all()
    db.execute(delete(TrainingInteraction).where(TrainingInteraction.student_key == key))
    last = None
    for i, (question, answer) in enumerate(rows):
        gap = (answer.answered_at - last).days if last else 0
        last = answer.answered_at
        db.add(
            TrainingInteraction(
                student_key=key,
                position=i,
                topic_key=hashlib.sha256(f"{key}{question.topic_id}".encode()).hexdigest()[:16],
                type=question.type,
                level=question.level,
                is_correct=bool(answer.marks),
                seconds=answer.response_ms / 1000,
                days_before=gap,
            )
        )
    db.flush()
    return len(rows)
