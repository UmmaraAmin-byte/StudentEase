import uuid
from datetime import UTC, datetime

from fastapi import APIRouter

from app.api.deps import CurrentUser, Db
from app.api.v1.schemas import (
    AnswerIn,
    AssessmentDetail,
    AssessmentIn,
    AssessmentOut,
    MarkedOut,
    NextOut,
    PaperOut,
    PassageRef,
    PointOut,
    QuestionOut,
    ResultOut,
    ReviewIn,
    ReviewOut,
    SavedOut,
    TopicResult,
)
from app.db.models import Assessment, Mode, QuestionType, Stage
from app.errors import AppError
from app.services import academics, assessments, papers
from app.services.assessments import ItemView

router = APIRouter(tags=["assessments"])


def _summary(row: Assessment, total: tuple[int, float, float] = (0, 0, 0)) -> dict[str, object]:
    out = AssessmentOut.model_validate(row)
    out.answered = total[0]
    if row.stage == Stage.finished:
        out.marks, out.max_marks = total[1], total[2]
    return out.model_dump()


def _question(view: ItemView) -> dict[str, object]:
    """Never the key: the student may still be answering."""
    q = view.question
    return {
        "item_id": view.item.id,
        "position": view.item.position,
        "topic": view.topic.name,
        "type": q.type,
        "level": q.level,
        "body": q.body,
        "options": q.options,
        "max_marks": q.max_marks,
        "answer": view.answer.text if view.answer else None,
    }


def _marked(view: ItemView) -> MarkedOut:
    q, a = view.question, view.answer
    assert a and a.marks is not None and a.marked_by  # noqa: S101 - callers check the stage
    correct = q.answer_key[0] if q.answer_key else None
    if correct and q.type == QuestionType.mcq:
        correct = q.options[int(correct)]
    source = None
    if view.material:
        source = PassageRef(
            material_id=view.material.id,
            material_name=view.material.name,
            page_no=q.page_no,
            page_label=q.page_label,
            quote=q.quote,
        )
    return MarkedOut(
        **_question(view),
        answer_id=a.id,
        marks=a.marks,
        marked_by=a.marked_by,
        confidence=a.confidence,
        feedback=a.feedback,
        misconception=a.misconception,
        points=[PointOut.model_validate(p) for p in a.points],
        correct_answer=correct,
        explanation=q.explanation,
        source=source,
        review=ReviewOut.model_validate(view.review) if view.review else None,
    )


def _detail(db: Db, row: Assessment) -> AssessmentDetail:
    running = row.stage == Stage.in_progress
    left = None
    if running and row.deadline_at:
        left = max(0, round((row.deadline_at - datetime.now(UTC)).total_seconds()))
    shown = assessments.items(db, row) if running and row.mode != Mode.quiz else []
    total = assessments.totals(db, [row]).get(row.id, (0, 0, 0))
    return AssessmentDetail(
        **_summary(row, total),
        seconds_left=left,
        questions=[QuestionOut(**_question(v)) for v in shown],
    )


@router.get("/courses/{course_id}/papers")
def list_papers(course_id: uuid.UUID, user: CurrentUser, db: Db) -> list[PaperOut]:
    """The kinds of graded work that a practice test can imitate."""
    academics.get_course(db, user.id, course_id)
    there = papers.documents(db, user.id, course_id)
    found = []
    for paper, plan in papers.BLUEPRINTS.items():
        like = next((c for c in plan.like if there.get(c)), plan.like[0])
        found.append(
            PaperOut(
                paper=paper,
                minutes=plan.minutes,
                shortest=plan.shortest,
                counts=plan.counts,
                like=like,
                examples=there.get(like, 0),
            )
        )
    return found


@router.post("/courses/{course_id}/assessments", status_code=202)
def create_assessment(
    course_id: uuid.UUID, body: AssessmentIn, user: CurrentUser, db: Db
) -> AssessmentOut:
    course = academics.get_course(db, user.id, course_id)
    row = assessments.create(
        db, course, body.mode, body.topic_ids, body.types, body.level, body.question_count,
        body.minutes, paper=body.paper,
    )  # fmt: skip
    return AssessmentOut(**_summary(row))


@router.get("/courses/{course_id}/assessments")
def list_assessments(course_id: uuid.UUID, user: CurrentUser, db: Db) -> list[AssessmentOut]:
    academics.get_course(db, user.id, course_id)
    rows = assessments.list_all(db, user.id, course_id)
    totals = assessments.totals(db, rows)
    return [AssessmentOut(**_summary(row, totals.get(row.id, (0, 0, 0)))) for row in rows]


@router.get("/assessments/{assessment_id}")
def read_assessment(assessment_id: uuid.UUID, user: CurrentUser, db: Db) -> AssessmentDetail:
    return _detail(db, assessments.get(db, user.id, assessment_id))


@router.delete("/assessments/{assessment_id}", status_code=204)
def delete_assessment(assessment_id: uuid.UUID, user: CurrentUser, db: Db) -> None:
    """Only before it is started. Results are kept."""
    assessments.remove(db, assessments.get(db, user.id, assessment_id))


@router.post("/assessments/{assessment_id}/start")
def start_assessment(assessment_id: uuid.UUID, user: CurrentUser, db: Db) -> AssessmentDetail:
    row = assessments.get(db, user.id, assessment_id)
    assessments.start(db, row)
    return _detail(db, row)


@router.get("/assessments/{assessment_id}/next")
def next_question(assessment_id: uuid.UUID, user: CurrentUser, db: Db) -> NextOut:
    view = assessments.next_item(db, assessments.get(db, user.id, assessment_id))
    return NextOut(question=QuestionOut(**_question(view)) if view else None)


@router.put("/assessments/{assessment_id}/answers/{item_id}")
def save_answer(
    assessment_id: uuid.UUID, item_id: uuid.UUID, body: AnswerIn, user: CurrentUser, db: Db
) -> SavedOut:
    row = assessments.get(db, user.id, assessment_id)
    # The end of the time must be saved even though this answer is refused.
    if row.stage != Stage.in_progress:
        db.commit()
        raise AppError(409, "test_over", "This test is over. Your saved answers were kept.")
    view = assessments.answer(db, row, item_id, body.text, body.response_ms)
    return SavedOut(
        marked=_marked(view) if row.mode == Mode.quiz else None,
        finished=row.stage != Stage.in_progress,
    )


@router.post("/assessments/{assessment_id}/submit")
def submit_assessment(assessment_id: uuid.UUID, user: CurrentUser, db: Db) -> AssessmentDetail:
    row = assessments.get(db, user.id, assessment_id)
    assessments.submit(db, row)
    return _detail(db, row)


@router.get("/assessments/{assessment_id}/result")
def read_result(assessment_id: uuid.UUID, user: CurrentUser, db: Db) -> ResultOut:
    row = assessments.get(db, user.id, assessment_id)
    if row.stage != Stage.finished:
        raise AppError(409, "not_finished", "The result is not ready yet")
    views = assessments.items(db, row)
    marked = [_marked(v) for v in views]
    topics: dict[uuid.UUID, TopicResult] = {}
    for view, item in zip(views, marked, strict=True):
        t = topics.setdefault(
            view.topic.id,
            TopicResult(
                topic_id=view.topic.id, name=view.topic.name, questions=0, marks=0, max_marks=0
            ),
        )
        t.questions += 1
        t.marks += item.marks
        t.max_marks += item.max_marks
    total = (len(marked), sum(m.marks for m in marked), float(sum(m.max_marks for m in marked)))
    return ResultOut(
        assessment=AssessmentOut(**_summary(row, total)),
        estimated=any(m.marked_by == "ai" for m in marked),
        topics=sorted(topics.values(), key=lambda t: t.marks / t.max_marks),
        questions=marked,
    )


@router.post("/answers/{answer_id}/review")
def review_answer(answer_id: uuid.UUID, body: ReviewIn, user: CurrentUser, db: Db) -> MarkedOut:
    """Have an estimated mark checked again, once. It can go up or down."""
    return _marked(assessments.review(db, user.id, answer_id, body.reason))
