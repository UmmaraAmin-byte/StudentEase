"""Cards to review: wrong answers, and sentences from the student's own notes.

Nothing is asked of the LLM. Wrong answers come from finished questions, and the sentences are the
ones that the topic map found and checked. Each right answer makes the pause before a card comes
back longer. Reviews do not change the estimates, because a question that was seen before shows
memory of the question and not knowledge of the topic.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import (
    Answer,
    AssessmentItem,
    CardState,
    Course,
    Material,
    Question,
    Topic,
    TopicSource,
    User,
)
from app.errors import NotFound
from app.services import documents, mastery, plans
from app.services.documents import Hit

PAUSES = (1, 3, 7, 14, 30)  # days after each right answer in a row
LEARNED = 3  # right answers in a row after which a card counts as learned
AT_ONCE = 20
NEW_NOTES_A_DAY = 10


@dataclass
class Mistake:
    question: Question
    answer: Answer
    topic: Topic
    material: Material | None
    state: CardState | None


@dataclass
class Note:
    source: TopicSource
    topic: Topic
    hit: Hit
    state: CardState | None


@dataclass
class Deck:
    """`today` holds the cards to do now, the ones that are due first."""

    today: list[Mistake | Note]
    waiting: int  # due now, also the ones that do not fit into one round
    learned: int
    total: int


def mistakes(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> list[Mistake]:
    """Wrong answers, newest first. One that nobody can judge for sure is left out."""
    rows = db.execute(
        select(Question, Answer, Topic, Material, CardState)
        .join(AssessmentItem, AssessmentItem.question_id == Question.id)
        .join(Answer, Answer.item_id == AssessmentItem.id)
        .join(Topic, Topic.id == Question.topic_id)
        .outerjoin(Material, Material.id == Question.material_id)
        .outerjoin(CardState, CardState.question_id == Question.id)
        .where(Question.user_id == user_id, Question.course_id == course_id)
        .order_by(Answer.answered_at.desc(), Question.id)
    )
    return [Mistake(*row) for row in rows if mastery.judge(row[0], row[1]) is False]


def _notes(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> list[Note]:
    rows = db.execute(
        select(TopicSource, Topic, CardState)
        .join(Topic, Topic.id == TopicSource.topic_id)
        .outerjoin(
            CardState,
            (CardState.topic_id == TopicSource.topic_id)
            & (CardState.chunk_id == TopicSource.chunk_id),
        )
        .where(Topic.user_id == user_id, Topic.course_id == course_id, ~Topic.removed)
        .order_by(Topic.position, Topic.created_at, TopicSource.created_at, TopicSource.id)
    ).all()
    hits = {h.chunk.id: h for h in documents.load(db, user_id, [s.chunk_id for s, _, _ in rows])}
    return [
        Note(source, topic, hits[source.chunk_id], state)
        for source, topic, state in rows
        if source.chunk_id in hits
    ]


def deck(db: Session, user: User, course_id: uuid.UUID) -> Deck:
    today = plans.local(user)
    wrong, notes = mistakes(db, user.id, course_id), _notes(db, user.id, course_id)
    cards: list[Mistake | Note] = [*wrong, *notes]
    due = [c for c in cards if c.state and c.state.due_on <= today]
    due.sort(key=lambda c: c.state.due_on if c.state else today)
    started = sum(1 for n in notes if n.state and plans.local(user, n.state.created_at) == today)
    fresh: list[Mistake | Note] = [m for m in wrong if not m.state]
    fresh += [n for n in notes if not n.state][: max(0, NEW_NOTES_A_DAY - started)]
    now = due + fresh
    return Deck(
        today=now[:AT_ONCE],
        waiting=len(now),
        learned=sum(1 for c in cards if c.state and c.state.step >= LEARNED),
        total=len(cards),
    )


def _next_day(today: date, step: int, exam: date | None) -> date:
    day = today + timedelta(days=PAUSES[min(step, len(PAUSES)) - 1] if step else 1)
    # Everything comes back once more before the exam.
    if exam and day >= exam > today + timedelta(days=1):
        day = exam - timedelta(days=1)
    return day


def review(
    db: Session,
    user: User,
    course: Course,
    question_id: uuid.UUID | None,
    topic_id: uuid.UUID | None,
    chunk_id: uuid.UUID | None,
    right: bool,
) -> CardState:
    """Save how it went. The card must be one that this student has."""
    # Two tabs must not make the same row twice.
    db.scalar(select(Course.id).where(Course.id == course.id).with_for_update(key_share=True))
    state = None
    if question_id:
        found = next(
            (m for m in mistakes(db, user.id, course.id) if m.question.id == question_id), None
        )
        if found is None:
            raise NotFound("Card")
        state = found.state
    else:
        known = db.scalar(
            select(func.count())
            .select_from(TopicSource)
            .join(Topic, Topic.id == TopicSource.topic_id)
            .where(
                Topic.user_id == user.id,
                Topic.course_id == course.id,
                TopicSource.topic_id == topic_id,
                TopicSource.chunk_id == chunk_id,
            )
        )
        if not known:
            raise NotFound("Card")
        state = db.scalar(
            select(CardState).where(
                CardState.user_id == user.id,
                CardState.topic_id == topic_id,
                CardState.chunk_id == chunk_id,
            )
        )
    today = plans.local(user)
    if state is None:
        state = CardState(
            user_id=user.id, course_id=course.id, question_id=question_id, step=0, due_on=today
        )
        if not question_id:
            state.topic_id, state.chunk_id = topic_id, chunk_id
        db.add(state)
    elif state.due_on > today:
        return state  # a second answer on the same day does not count
    state.step = state.step + 1 if right else 0
    exam = plans.local(user, course.exam_at) if course.exam_at else None
    state.due_on = _next_day(today, state.step, exam)
    db.flush()
    return state


def waiting(db: Session, user: User) -> Sequence[tuple[Course, int]]:
    """Courses with cards to do today."""
    courses = db.scalars(
        select(Course).where(Course.user_id == user.id).order_by(Course.exam_at, Course.title)
    ).all()
    found = [(c, deck(db, user, c.id).waiting) for c in courses]
    return [(c, n) for c, n in found if n]
