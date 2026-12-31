"""Semesters and courses. Every query names the owner, and row-level security repeats the check."""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Course, Semester
from app.errors import AppError, NotFound


def list_semesters(
    db: Session, user_id: uuid.UUID, limit: int, offset: int
) -> tuple[Sequence[Semester], int]:
    owned = select(Semester).where(Semester.user_id == user_id)
    total = db.scalar(select(func.count()).select_from(owned.subquery())) or 0
    rows = db.scalars(
        owned.order_by(Semester.starts_on.desc(), Semester.id).limit(limit).offset(offset)
    )
    return rows.all(), total


def get_semester(db: Session, user_id: uuid.UUID, semester_id: uuid.UUID) -> Semester:
    row = db.scalar(select(Semester).where(Semester.id == semester_id, Semester.user_id == user_id))
    if row is None:
        raise NotFound("Semester")
    return row


def save_semester(db: Session, semester: Semester, values: dict[str, Any]) -> Semester:
    for name, value in values.items():
        setattr(semester, name, value)
    if semester.ends_on <= semester.starts_on:
        message = "The end date must be after the start date"
        raise AppError(422, "invalid_input", message, {"ends_on": message})
    try:
        with db.begin_nested():
            db.add(semester)
    except IntegrityError:
        message = "You already have a semester with this name"
        raise AppError(409, "name_taken", message, {"name": message}) from None
    return semester


def file_folders(db: Session, user_id: uuid.UUID, semester_id: uuid.UUID) -> list[str]:
    """Where the files of this semester's courses are stored."""
    courses = select(Course.id).where(Course.semester_id == semester_id, Course.user_id == user_id)
    return [f"{user_id}/{course_id}/" for course_id in db.scalars(courses)]


def list_courses(
    db: Session, user_id: uuid.UUID, semester_id: uuid.UUID | None, limit: int, offset: int
) -> tuple[Sequence[Course], int]:
    owned = select(Course).where(Course.user_id == user_id)
    if semester_id:
        owned = owned.where(Course.semester_id == semester_id)
    total = db.scalar(select(func.count()).select_from(owned.subquery())) or 0
    rows = db.scalars(
        owned.order_by(Course.exam_at.asc().nulls_last(), Course.title, Course.id)
        .limit(limit)
        .offset(offset)
    )
    return rows.all(), total


def get_course(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> Course:
    row = db.scalar(select(Course).where(Course.id == course_id, Course.user_id == user_id))
    if row is None:
        raise NotFound("Course")
    return row


def save_course(db: Session, course: Course, values: dict[str, Any]) -> Course:
    if "semester_id" in values:
        get_semester(db, course.user_id, values["semester_id"])
    exam_at = values.get("exam_at")
    # An unchanged past date is fine, so an old course can still be renamed.
    if exam_at and exam_at != course.exam_at and exam_at <= datetime.now(UTC):
        message = "The exam date must be in the future"
        raise AppError(422, "invalid_input", message, {"exam_at": message})
    for name, value in values.items():
        setattr(course, name, value)
    db.add(course)
    db.flush()
    return course
