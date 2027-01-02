"""The marks a teacher gave, and the rules that turn them into grades.

Only kept here. The web app calculates with them, so that a student sees at once what each mark
changes (frontend/src/features/marks/grades.ts).
"""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Course, CourseMarks, GradingRules
from app.errors import AppError
from app.services import mastery


def _part(kind: str, name: str, weight: float, count: int, out_of: float) -> dict[str, Any]:
    marks = [{"got": None, "out_of": out_of} for _ in range(count)]
    return {"kind": kind, "name": name, "weight": weight, "marks": marks}


# COMSATS University Islamabad. The grades are those of its Registrar's notification of
# 18 November 2021, for students admitted from Fall 2021. The weights are those of the notification
# of 7 December 2020. It counts quizzes and assignments as 25% together. Course handbooks of the
# university split that into 15% and 10%, with at least four of each.
COMSATS: dict[str, Any] = {
    "name": "COMSATS University Islamabad",
    "bands": [
        {"letter": letter, "lowest": lowest, "points": points}
        for letter, lowest, points in (
            ("A", 85, 4.0), ("A-", 80, 3.66), ("B+", 75, 3.33), ("B", 71, 3.0), ("B-", 68, 2.66),
            ("C+", 64, 2.33), ("C", 61, 2.0), ("C-", 58, 1.66), ("D+", 54, 1.3), ("D", 50, 1.0),
            ("F", 0, 0.0),
        )
    ],
    "rounds": True,
    "passes_apart": True,
    "parts": [
        _part("quiz", "Quizzes", 15, 4, 10),
        _part("assignment", "Assignments", 10, 4, 10),
        _part("midterm", "Midterm exam", 25, 1, 25),
        _part("final", "Final exam", 50, 1, 50),
        _part("lab_assignment", "Lab assignments", 25, 4, 10),
        _part("lab_midterm", "Lab midterm", 25, 1, 25),
        _part("lab_final", "Lab final", 50, 1, 50),
    ],
}  # fmt: skip


def rules(db: Session, user_id: uuid.UUID) -> GradingRules | None:
    return db.scalar(select(GradingRules).where(GradingRules.user_id == user_id))


def save_rules(db: Session, user_id: uuid.UUID, values: dict[str, Any]) -> GradingRules:
    # Two tabs that save the first rules at once must not make two rows.
    _lock(db, user_id)
    row = rules(db, user_id) or GradingRules(user_id=user_id)
    for name, value in values.items():
        setattr(row, name, value)
    db.add(row)
    db.flush()
    return row


def _lock(db: Session, key: uuid.UUID) -> None:
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(str(key), 0))))


def unsaved(user_id: uuid.UUID, course_id: uuid.UUID, own: GradingRules | None) -> CourseMarks:
    """What a course starts with: three credit hours without a lab, and no marks yet."""
    parts = own.parts if own else COMSATS["parts"]
    return CourseMarks(
        user_id=user_id,
        course_id=course_id,
        theory_credits=3,
        lab_credits=0,
        lab_share=0,
        parts=[p for p in parts if not p["kind"].startswith("lab_")],
        target=None,
        final_grade=None,
    )


def find(db: Session, course: Course) -> CourseMarks | None:
    return db.scalar(
        select(CourseMarks).where(
            CourseMarks.course_id == course.id, CourseMarks.user_id == course.user_id
        )
    )


def all_saved(db: Session, user_id: uuid.UUID) -> dict[uuid.UUID, CourseMarks]:
    rows = db.scalars(select(CourseMarks).where(CourseMarks.user_id == user_id))
    return {r.course_id: r for r in rows}


FEWEST_BEFORE_EXAM = 2


def predict_exam(row: CourseMarks) -> dict[str, Any] | None:
    """The likely mark of the theory's final, from the marks before it, by a model that was trained
    on real exam marks. None if the final is marked, or if there is too little to go by."""
    parts = [p for p in row.parts if not p["kind"].startswith("lab_") and p["marks"]]
    finals = [m for p in parts if p["kind"] == "final" for m in p["marks"]]
    if not finals or any(m["got"] is not None for m in finals):
        return None
    given, total = [], 0.0
    for part in parts:
        if part["kind"] == "final":
            continue
        total += part["weight"]
        weight = part["weight"] / len(part["marks"])
        for m in part["marks"]:
            if m["got"] is not None and m["out_of"]:
                percent = min(100.0, 100 * m["got"] / m["out_of"])
                given.append({"percent": percent, "weight": weight})
    if len(given) < FEWEST_BEFORE_EXAM:
        return None
    done = min(1.0, sum(m["weight"] for m in given) / total) if total else 1.0
    return mastery.call("POST", "/predict/exam", {"marks": given, "done": done})


def save(db: Session, course: Course, values: dict[str, Any]) -> CourseMarks:
    own = rules(db, course.user_id)
    letters = {b["letter"] for b in (own.bands if own else COMSATS["bands"])}
    for name in ("target", "final_grade"):
        if values[name] is not None and values[name] not in letters:
            message = "Choose a grade of your own scale"
            raise AppError(422, "invalid_input", message, {name: message})
    _lock(db, course.id)
    row = find(db, course) or CourseMarks(user_id=course.user_id, course_id=course.id)
    for name, value in values.items():
        setattr(row, name, value)
    db.add(row)
    db.flush()
    return row
