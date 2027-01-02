"""Quizzes, diagnostic tests and mock exams, from the order to the result."""

import logging
import math
import uuid
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import cycle

from sqlalchemy import exists, func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.db.models import (
    Answer,
    Assessment,
    AssessmentItem,
    Course,
    GradeReview,
    Level,
    MarkedBy,
    Material,
    Mode,
    Paper,
    Question,
    QuestionType,
    Stage,
    Topic,
)
from app.db.session import act_as
from app.errors import AppError, NotFound
from app.platform import llm
from app.services import consents, marking, papers, plans, questions
from app.services.questions import KEYED, Order

log = logging.getLogger("examready")
T = QuestionType
LEVELS = list(Level)
MIXED = (Level.easy, Level.medium, Level.medium, Level.difficult)
# Our own estimate of the minutes one question takes. It decides how many fit into an exam.
MINUTES = {
    T.mcq: 1.5,
    T.true_false: 1,
    T.blank: 1,
    T.short: 4,
    T.scenario: 8,
    T.programming: 12,
    T.long: 15,
    T.project: 60,
}
MOST_QUESTIONS = 40
MOST_DIAGNOSTIC_TOPICS = 20
# An answer sent in the last second still has to travel.
GRACE = timedelta(seconds=5)
STUCK_AFTER = timedelta(minutes=10)


# --- Planning --------------------------------------------------------------------------


def create(
    db: Session,
    course: Course,
    mode: Mode,
    topic_ids: list[uuid.UUID],
    types: list[QuestionType],
    level: Level | None,
    count: int,
    minutes: int | None,
    tool_call_id: uuid.UUID | None = None,
    paper: Paper | None = None,
) -> Assessment:
    user_id = course.user_id
    consents.require_ai(db, user_id)
    if db.scalar(
        select(
            exists().where(
                Assessment.user_id == user_id,
                Assessment.course_id == course.id,
                Assessment.stage == Stage.preparing,
                Assessment.stage_at > datetime.now(UTC) - STUCK_AFTER,
            )
        )
    ):
        raise AppError(409, "already_preparing", "Another test of this course is being prepared")
    available = questions.topics_with_material(db, user_id, course.id)
    if not available:
        message = "Build the topic map first. Questions are made from topics with material."
        raise AppError(409, "no_topics", message)
    topics = [t for t in available if t.id in topic_ids] if topic_ids else list(available)
    if topic_ids and len(topics) != len(set(topic_ids)):
        message = "Choose topics that have material in your documents"
        raise AppError(422, "invalid_input", message, {"topic_ids": message})
    if mode == Mode.diagnostic:
        types, level, minutes = [T.mcq], Level.medium, None
        topics = topics[:MOST_DIAGNOSTIC_TOPICS]
        count = len(topics) * (2 if len(topics) <= 8 else 1)
    if paper:
        types, minutes = list(papers.BLUEPRINTS[paper].counts), papers.time(paper, minutes)
    row = Assessment(
        user_id=user_id,
        course_id=course.id,
        mode=mode,
        stage=Stage.preparing,
        stage_at=datetime.now(UTC),
        level=level,
        types=list(dict.fromkeys(types)),
        topic_ids=[str(t.id) for t in topics],
        question_count=count,
        minutes=minutes,
        paper=paper,
        tool_call_id=tool_call_id,
    )
    if mode == Mode.mock:
        row.question_count = len(plan(row, topics))  # refuses a time that does not fit
    db.add(row)
    _queue(db, row, "prepare_assessment", "The test could not be started. Try again.")
    return row


def plan(row: Assessment, topics: Sequence[Topic]) -> list[Order]:
    """The questions to make. A quiz that adapts needs a choice at every level."""
    types = [T(t) for t in row.types]
    if row.paper:
        return _share(topics, papers.questions(row.paper, row.minutes), row.level)
    if row.mode == Mode.mock:
        return _exam(topics, types, row.level, row.minutes or 0)
    next_topic, next_type = cycle(topics), cycle(types)
    levels = [row.level] * row.question_count
    if row.level is None:
        # Enough to stay at one level for most of the quiz. After that the nearest one is used.
        levels = [x for x in LEVELS for _ in range(math.ceil(row.question_count * 2 / 3))]
    return [Order(next(next_topic).id, next(next_type), x or Level.medium) for x in levels]


def _exam(
    topics: Sequence[Topic], types: list[QuestionType], level: Level | None, minutes: int
) -> list[Order]:
    """Fill the time with the chosen formats in turn."""
    chosen: list[QuestionType] = []
    left = float(minutes)
    while len(chosen) < MOST_QUESTIONS:
        fits = [t for t in types if MINUTES[t] <= left]
        if not fits:
            break
        chosen.append(min(fits, key=lambda t: (chosen.count(t), types.index(t))))
        left -= MINUTES[chosen[-1]]
    if not chosen:
        message = "This time is too short for the chosen question types"
        raise AppError(422, "invalid_input", message, {"minutes": message})
    if T.project in types and T.project not in chosen:
        message = "This time is too short for a project next to the other question types"
        raise AppError(422, "invalid_input", message, {"minutes": message})
    if left > 0.2 * minutes and len(chosen) == MOST_QUESTIONS:
        message = f"An exam has at most {MOST_QUESTIONS} questions. Take less time or longer types."
        raise AppError(422, "invalid_input", message, {"minutes": message})
    return _share(topics, chosen, level)


def _share(topics: Sequence[Topic], chosen: list[QuestionType], level: Level | None) -> list[Order]:
    """Give each question a topic. The topics share the time by their exam weight."""
    chosen = sorted(chosen, key=list(T).index)
    known = [t.exam_weight for t in topics if t.exam_weight]
    usual = sum(known) / len(known) if known else 1
    weights = {t.id: usual if t.exam_weight is None else t.exam_weight for t in topics}
    if not any(weights.values()):
        weights = dict.fromkeys(weights, 1)
    used: dict[uuid.UUID, float] = dict.fromkeys(weights, 0)
    orders = []
    for kind, mixed in zip(chosen, cycle(MIXED), strict=False):
        # The topic that is furthest below its share of the time comes next.
        spent = sum(used.values()) + MINUTES[kind]
        total = sum(weights.values())
        topic = max(weights, key=lambda t: weights[t] / total * spent - used[t])
        used[topic] += MINUTES[kind]
        orders.append(Order(topic, kind, level or mixed))
    return orders


def _queue(db: Session, row: Assessment, task: str, message: str) -> None:
    """Save first, so that the worker finds the row."""
    db.commit()
    act_as(db, row.user_id)
    from app.workers import tasks

    try:
        getattr(tasks, task).delay(str(row.user_id), str(row.id))
    except tasks.QUEUE_ERRORS:
        log.exception("The job queue is not reachable")
        if row.stage == Stage.preparing:
            set_stage(row, Stage.failed)
        row.note = message
    db.flush()
    db.refresh(row)


def set_stage(row: Assessment, stage: Stage, note: str | None = None) -> None:
    row.stage, row.note, row.stage_at = stage, note, datetime.now(UTC)


def prepare(db: Session, user_id: uuid.UUID, assessment_id: uuid.UUID) -> None:
    """Runs in the worker."""
    row = find(db, user_id, assessment_id)
    if row is None or row.stage != Stage.preparing:
        return
    order = {t: i for i, t in enumerate(row.topic_ids)}
    topics = sorted(
        (
            t
            for t in questions.topics_with_material(db, user_id, row.course_id)
            if str(t.id) in order
        ),
        key=lambda t: order[str(t.id)],
    )
    orders = plan(row, topics) if topics else []
    made = questions.supply(db, user_id, row.course_id, orders, row.paper)

    row = find(db, user_id, assessment_id, lock=True)
    if row is None:  # deleted meanwhile
        return
    # Two tests prepared at once must not take the same question.
    db.scalar(select(Course.id).where(Course.id == row.course_id).with_for_update())
    free = {
        q.id
        for q in questions.unused(
            db, user_id, row.course_id, [t.id for t in topics], [T(t) for t in row.types]
        )
    }
    made = [q for q in made if q.id in free]
    wanted = row.question_count
    row.question_count = min(wanted, len(made))
    if not made:
        set_stage(row, Stage.failed, "No good questions could be made from these topics")
        return
    if row.mode != Mode.quiz:  # a quiz picks its questions one by one
        made.sort(key=lambda q: list(T).index(q.type))
        db.add_all(
            AssessmentItem(user_id=user_id, assessment_id=row.id, question_id=q.id, position=i)
            for i, q in enumerate(made, 1)
        )
    short = row.question_count < wanted
    note = (
        f"{row.question_count} of {wanted} questions are ready. The others did not pass our checks."
    )
    if short and row.minutes:
        # Less to answer, so less time. The marks of each minute stay about the same.
        share = sum(MINUTES[q.type] for q in made) / sum(MINUTES[o.type] for o in orders)
        row.minutes = max(5, round(row.minutes * share))
        note += f" The time is now {row.minutes} minutes."
    set_stage(
        row,
        Stage.ready,
        f"{note} For a full test, delete this one and prepare it again." if short else None,
    )
    db.flush()


# --- Reading ---------------------------------------------------------------------------


def find(
    db: Session, user_id: uuid.UUID, assessment_id: uuid.UUID, lock: bool = False
) -> Assessment | None:
    query = select(Assessment).where(Assessment.id == assessment_id, Assessment.user_id == user_id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    return db.scalar(query)


def get(db: Session, user_id: uuid.UUID, assessment_id: uuid.UUID) -> Assessment:
    """Locked, so two tabs cannot change it at once. An exam whose time is over ends here, if
    the worker has not ended it already."""
    row = find(db, user_id, assessment_id, lock=True)
    if row is None:
        raise NotFound("Test")
    end_if_over(db, row)
    return row


def list_all(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> Sequence[Assessment]:
    query = (
        select(Assessment)
        .where(Assessment.user_id == user_id, Assessment.course_id == course_id)
        .order_by(Assessment.created_at.desc())
        .limit(200)
    )
    rows = db.scalars(query).all()
    over = [r.id for r in rows if _is_over(r)]
    for assessment_id in over:
        get(db, user_id, assessment_id)
    return db.scalars(query).all() if over else rows


@dataclass
class ItemView:
    item: AssessmentItem
    question: Question
    topic: Topic
    answer: Answer | None
    material: Material | None
    review: GradeReview | None


def items(db: Session, row: Assessment) -> list[ItemView]:
    rows = db.execute(
        select(AssessmentItem, Question, Topic, Answer, Material, GradeReview)
        .join(Question, Question.id == AssessmentItem.question_id)
        .join(Topic, Topic.id == Question.topic_id)
        .outerjoin(Answer, Answer.item_id == AssessmentItem.id)
        .outerjoin(Material, Material.id == Question.material_id)
        .outerjoin(GradeReview, GradeReview.answer_id == Answer.id)
        .where(AssessmentItem.assessment_id == row.id, AssessmentItem.user_id == row.user_id)
        .order_by(AssessmentItem.position)
    )
    return [ItemView(*r) for r in rows]


def totals(db: Session, rows: Sequence[Assessment]) -> dict[uuid.UUID, tuple[int, float, float]]:
    """For each test: answers given, marks and possible marks."""
    found = db.execute(
        select(
            AssessmentItem.assessment_id,
            func.count(Answer.id),
            func.coalesce(func.sum(Answer.marks), 0),
            func.coalesce(func.sum(Question.max_marks), 0),
        )
        .join(Question, Question.id == AssessmentItem.question_id)
        .outerjoin(Answer, Answer.item_id == AssessmentItem.id)
        .where(AssessmentItem.assessment_id.in_([r.id for r in rows]))
        .group_by(AssessmentItem.assessment_id)
    )
    return {r[0]: (r[1], float(r[2]), float(r[3])) for r in found}


# --- Taking a test ---------------------------------------------------------------------


def _is_over(row: Assessment) -> bool:
    return (
        row.stage == Stage.in_progress
        and row.deadline_at is not None
        and datetime.now(UTC) > row.deadline_at + GRACE
    )


def end_if_over(db: Session, row: Assessment) -> None:
    if _is_over(row):
        finish(db, row)


def start(db: Session, row: Assessment) -> None:
    if row.stage == Stage.in_progress:
        return
    if row.stage != Stage.ready:
        raise AppError(409, "not_ready", "This test cannot be started")
    set_stage(row, Stage.in_progress, row.note)
    row.started_at = datetime.now(UTC)
    if row.minutes is None:
        return
    row.deadline_at = row.started_at + timedelta(minutes=row.minutes)
    ends = row.deadline_at + GRACE + timedelta(seconds=1)
    db.commit()
    act_as(db, row.user_id)
    from app.workers import tasks

    try:
        tasks.end_assessment.apply_async((str(row.user_id), str(row.id)), eta=ends)
    except tasks.QUEUE_ERRORS:
        # The exam still ends on time, but is marked only when the student comes back.
        log.exception("The job queue is not reachable")


def next_item(db: Session, row: Assessment) -> ItemView | None:
    """The open question of a quiz, or a new one at the level that fits. None at the end."""
    if row.mode != Mode.quiz:
        raise AppError(409, "not_a_quiz", "This test shows all its questions at once")
    if row.stage != Stage.in_progress:
        return None
    views = items(db, row)
    if views and views[-1].answer is None:
        return views[-1]
    question = _choose(db, row, views) if len(views) < row.question_count else None
    if question is None:
        finish(db, row)
        return None
    db.add(
        AssessmentItem(
            user_id=row.user_id,
            assessment_id=row.id,
            question_id=question.id,
            position=len(views) + 1,
        )
    )
    db.flush()
    return items(db, row)[-1]


def _choose(db: Session, row: Assessment, views: list[ItemView]) -> Question | None:
    # Another quiz of the course may be choosing at the same moment.
    db.scalar(select(Course.id).where(Course.id == row.course_id).with_for_update())
    topic_ids = [uuid.UUID(t) for t in row.topic_ids]
    stock = questions.unused(db, row.user_id, row.course_id, topic_ids, [T(t) for t in row.types])
    if not stock:
        return None
    asked = Counter(v.question.topic_id for v in views)
    formats = Counter(v.question.type for v in views)
    wanted = _levels(db, row, views)

    def fit(q: Question) -> tuple[int, int, int]:
        away = abs(LEVELS.index(q.level) - LEVELS.index(wanted[q.topic_id]))
        return away, asked[q.topic_id], formats[q.type]

    return min(stock, key=fit)


def _levels(db: Session, row: Assessment, views: list[ItemView]) -> dict[uuid.UUID, Level]:
    """The level for each topic: one step up after a right answer, one step down after a wrong
    one. A topic without answers follows the last answer of this quiz, or starts at medium."""
    topic_ids = [uuid.UUID(t) for t in row.topic_ids]
    if row.level:
        return dict.fromkeys(topic_ids, row.level)
    last = db.execute(
        select(Question.topic_id, Question.level, Answer.marks)
        .ext(distinct_on(Question.topic_id))
        .join(AssessmentItem, AssessmentItem.question_id == Question.id)
        .join(Answer, Answer.item_id == AssessmentItem.id)
        .where(
            Answer.user_id == row.user_id,
            Question.topic_id.in_(topic_ids),
            Question.type.in_(KEYED),
            Answer.marks.is_not(None),
        )
        .order_by(Question.topic_id, Answer.answered_at.desc())
    ).all()
    here = views[-1] if views else None
    start = Level.medium
    if here and here.answer:
        start = step(here.question.level, bool(here.answer.marks))
    levels = dict.fromkeys(topic_ids, start)
    levels.update({t: step(level, bool(marks)) for t, level, marks in last})
    return levels


def step(level: Level, right: bool) -> Level:
    at = LEVELS.index(level) + (1 if right else -1)
    return LEVELS[max(0, min(at, len(LEVELS) - 1))]


def answer(
    db: Session, row: Assessment, item_id: uuid.UUID, text: str, response_ms: int
) -> ItemView:
    """Save an answer. In a quiz it is marked at once and is final."""
    if row.stage != Stage.in_progress:
        raise AppError(409, "test_over", "This test is over. Your saved answers were kept.")
    view = next((v for v in items(db, row) if v.item.id == item_id), None)
    if view is None:
        raise NotFound("Question")
    if text and not marking.is_valid(view.question, text):
        message = "Choose one of the options"
        raise AppError(422, "invalid_input", message, {"text": message})
    now = datetime.now(UTC)
    since_start = int((now - (row.started_at or now)).total_seconds() * 1000)
    response_ms = min(response_ms, since_start)
    if row.mode == Mode.quiz and view.answer:
        raise AppError(409, "already_answered", "You have already answered this question")
    if view.answer is None:
        view.answer = Answer(user_id=row.user_id, item_id=item_id, points=[])
        db.add(view.answer)
    view.answer.text, view.answer.response_ms, view.answer.answered_at = text, response_ms, now
    if row.mode == Mode.quiz:
        marking.mark_by_key(view.question, view.answer)
        db.flush()
        if view.item.position >= row.question_count:
            finish(db, row)
    db.flush()
    return view


def finish(db: Session, row: Assessment) -> None:
    """End the test and mark what has a key. The worker marks written answers."""
    now = datetime.now(UTC)
    row.submitted_at = min(now, row.deadline_at) if row.deadline_at else now
    waiting = False
    for view in items(db, row):
        if view.answer is None:
            if row.mode == Mode.quiz:
                db.delete(view.item)  # shown, but the student stopped before it
                continue
            view.answer = Answer(
                user_id=row.user_id, item_id=view.item.id, text="", response_ms=0, points=[]
            )
            db.add(view.answer)
        if view.answer.marks is None:
            marking.mark_by_key(view.question, view.answer)
            waiting = waiting or view.answer.marks is None
    set_stage(row, Stage.marking if waiting else Stage.finished, row.note)
    db.flush()
    update_mastery_later(db, row)
    if waiting:
        row.note = None
        _queue(db, row, "mark_assessment", "Marking could not start. Try again.")


def submit(db: Session, row: Assessment) -> None:
    """Also asks for marking again, if the AI service failed the first time."""
    if row.stage == Stage.in_progress:
        finish(db, row)
    elif row.stage == Stage.marking:
        if row.note or row.stage_at < datetime.now(UTC) - STUCK_AFTER:
            set_stage(row, Stage.marking)
            _queue(db, row, "mark_assessment", "Marking could not start. Try again.")
    elif row.stage != Stage.finished:
        raise AppError(409, "not_started", "This test has not started")


def mark_rest(db: Session, user_id: uuid.UUID, assessment_id: uuid.UUID) -> None:
    """Runs in the worker. Every group of marks is saved, so a failure loses none of them."""
    for _ in range(2):
        row = find(db, user_id, assessment_id)
        if row is None or row.stage != Stage.marking:
            return
        consents.require_ai(db, user_id)
        left = [v for v in items(db, row) if v.answer and v.answer.marks is None]
        for i in range(0, len(left), marking.ANSWERS_PER_REQUEST):
            group = [
                (v.question, v.answer)
                for v in left[i : i + marking.ANSWERS_PER_REQUEST]
                if v.answer
            ]
            db.commit()  # frees the database while the LLM works
            marks = marking.mark_written(user_id, [(q, a.text) for q, a in group])
            act_as(db, user_id)
            for (_, given), mark in zip(group, marks, strict=True):
                if mark:
                    mark.put_on(given)
            db.commit()
            act_as(db, user_id)
    row = find(db, user_id, assessment_id, lock=True)
    if row is not None:
        close_if_marked(db, row)


def close_if_marked(db: Session, row: Assessment) -> None:
    if row.stage != Stage.marking:
        return
    if any(v.answer and v.answer.marks is None for v in items(db, row)):
        row.note = "Some answers could not be marked. Try again."
    else:
        set_stage(row, Stage.finished)
        update_mastery_later(db, row)
    db.flush()


def update_mastery_later(db: Session, row: Assessment) -> None:
    """A new prediction must never hold up or undo the student's result."""
    if row.stage == Stage.finished:
        db.flush()
        plans.tick_from_test(db, row)
    db.commit()
    act_as(db, row.user_id)
    from app.workers import tasks

    try:
        tasks.update_mastery.delay(str(row.user_id), str(row.course_id))
    except tasks.QUEUE_ERRORS:
        log.exception("The job queue is not reachable")


def remove(db: Session, row: Assessment) -> None:
    if row.started_at:
        raise AppError(409, "already_started", "A test that was started stays in your history")
    db.delete(row)
    db.flush()


# --- Challenging a mark ----------------------------------------------------------------


def review(db: Session, user_id: uuid.UUID, answer_id: uuid.UUID, reason: str) -> ItemView:
    found = db.execute(
        select(Assessment, Answer)
        .join(AssessmentItem, AssessmentItem.assessment_id == Assessment.id)
        .join(Answer, Answer.item_id == AssessmentItem.id)
        .where(Answer.id == answer_id, Answer.user_id == user_id)
    ).one_or_none()
    if found is None:
        raise NotFound("Answer")
    row, given = found
    view = next(v for v in items(db, row) if v.item.id == given.item_id)
    if given.marked_by != MarkedBy.ai or row.stage != Stage.finished:
        message = "Only a finished, estimated mark can be challenged"
        raise AppError(409, "not_reviewable", message)
    if view.review:
        raise AppError(409, "already_reviewed", "This mark was already checked again")
    consents.require_ai(db, user_id)
    db.commit()  # frees the database while the LLM works
    try:
        mark = marking.mark_written(user_id, [(view.question, given.text)], reason)[0]
    except llm.LlmUnavailable:
        mark = None
    if mark is None:
        raise AppError(
            503, "ai_busy", "The AI service is busy or its free limit is used up. Try again later."
        )
    act_as(db, user_id)
    given = db.scalars(select(Answer).where(Answer.id == answer_id).with_for_update()).one()
    if db.scalar(select(exists().where(GradeReview.answer_id == answer_id))):
        raise AppError(409, "already_reviewed", "This mark was already checked again")
    view.review = GradeReview(
        user_id=user_id,
        answer_id=answer_id,
        reason=reason,
        old_marks=given.marks,
        new_marks=mark.marks,
    )
    db.add(view.review)
    mark.put_on(given)
    db.flush()
    update_mastery_later(db, row)
    view.answer = given
    return view
