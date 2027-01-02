import uuid

from fastapi import APIRouter

from app.api.deps import CurrentUser, Db
from app.api.v1.schemas import CourseMarksIn, CourseMarksOut, ExamPrediction, GradingIn, GradingOut
from app.db.models import CourseMarks, GradingRules
from app.services import academics, marks, mastery

router = APIRouter(tags=["marks"])
MOST_COURSES = 200


def _rules(row: GradingRules | None) -> GradingOut:
    if row is None:
        return GradingOut(**marks.COMSATS, earlier=[], degree_credits=None, target_cgpa=None)
    out = GradingOut.model_validate(row)
    out.saved = True
    return out


def _marks(row: CourseMarks, saved: bool) -> CourseMarksOut:
    out = CourseMarksOut.model_validate(row)
    out.saved = saved
    return out


@router.get("/me/grading")
def read_grading(user: CurrentUser, db: Db) -> GradingOut:
    """The student's own rules, or those of COMSATS."""
    return _rules(marks.rules(db, user.id))


@router.put("/me/grading")
def save_grading(body: GradingIn, user: CurrentUser, db: Db) -> GradingOut:
    return _rules(marks.save_rules(db, user.id, body.model_dump(mode="json")))


@router.get("/me/marks")
def read_all_marks(user: CurrentUser, db: Db) -> list[CourseMarksOut]:
    """One for each course, also for those without marks."""
    courses, _ = academics.list_courses(db, user.id, None, limit=MOST_COURSES, offset=0)
    saved, own = marks.all_saved(db, user.id), marks.rules(db, user.id)
    return [
        _marks(saved.get(c.id) or marks.unsaved(user.id, c.id, own), c.id in saved) for c in courses
    ]


@router.get("/courses/{course_id}/marks")
def read_marks(course_id: uuid.UUID, user: CurrentUser, db: Db) -> CourseMarksOut:
    course = academics.get_course(db, user.id, course_id)
    row = marks.find(db, course)
    return _marks(
        row or marks.unsaved(user.id, course.id, marks.rules(db, user.id)), row is not None
    )


@router.get("/courses/{course_id}/exam-prediction")
def read_exam_prediction(course_id: uuid.UUID, user: CurrentUser, db: Db) -> ExamPrediction | None:
    """Empty while fewer than two marks are saved, and once the final is marked."""
    row = marks.find(db, academics.get_course(db, user.id, course_id))
    try:
        found = marks.predict_exam(row) if row else None
    except mastery.PredictionUnavailable:
        return None  # the page then estimates in the other ways
    return ExamPrediction.model_validate(found) if found else None


@router.put("/courses/{course_id}/marks")
def save_marks(
    course_id: uuid.UUID, body: CourseMarksIn, user: CurrentUser, db: Db
) -> CourseMarksOut:
    course = academics.get_course(db, user.id, course_id)
    return _marks(marks.save(db, course, body.model_dump(mode="json")), True)
