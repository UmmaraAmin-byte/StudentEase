"""The sample students, whose names, marks and answers are invented (see app.demo.students).

They can be listed and opened by an administrator, by the demo student and by each other. Nobody
else learns that they exist, and no real student is ever in this list.
"""

import enum
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import ColumnElement, exists, func, or_, select
from sqlalchemy.orm import Session

from app import demo
from app.db.models import Role, SampleStudent, User
from app.errors import NotFound


class Sort(enum.StrEnum):
    number = "number"
    best_cgpa = "best_cgpa"
    least_ready = "least_ready"


def is_sample(db: Session, user_id: uuid.UUID) -> bool:
    return db.get(SampleStudent, user_id) is not None


def may_see(db: Session, user: User) -> bool:
    known = user.role == Role.admin or user.email == demo.EMAIL or is_sample(db, user.id)
    return known and bool(db.scalar(select(exists().where(SampleStudent.number > 0))))


def require(db: Session, user: User) -> None:
    if not may_see(db, user):
        raise NotFound("Page")


@dataclass
class Found:
    rows: Sequence[tuple[SampleStudent, User]]
    total: int


def _wanted(q: str, semester: int | None, programme: str | None) -> list[ColumnElement[bool]]:
    found: list[ColumnElement[bool]] = [User.id == SampleStudent.student_id]
    if q.strip():
        columns = (User.full_name, User.email, SampleStudent.registration)
        found.append(or_(*(c.icontains(q.strip(), autoescape=True) for c in columns)))
    if semester:
        found.append(SampleStudent.semester == semester)
    if programme:
        found.append(SampleStudent.programme == programme)
    return found


def find(
    db: Session,
    q: str,
    semester: int | None,
    programme: str | None,
    sort: Sort,
    limit: int,
    offset: int,
) -> Found:
    order: dict[Sort, ColumnElement[Any]] = {
        Sort.number: SampleStudent.number.asc(),
        Sort.best_cgpa: SampleStudent.cgpa.desc().nulls_last(),
        Sort.least_ready: SampleStudent.readiness.asc().nulls_last(),
    }
    wanted = _wanted(q, semester, programme)
    rows = db.execute(
        select(SampleStudent, User)
        .where(*wanted)
        .order_by(order[sort], SampleStudent.number)
        .limit(limit)
        .offset(offset)
    )
    total = db.scalar(select(func.count(SampleStudent.student_id)).where(*wanted))
    return Found([(s, u) for s, u in rows], total or 0)


@dataclass
class Summary:
    students: int
    courses: int
    answers: int
    cgpa: float | None
    readiness: float | None
    semesters: list[tuple[int, int]]
    programmes: list[str]


def summary(db: Session) -> Summary:
    s = SampleStudent
    row = db.execute(
        select(
            func.count(),
            func.coalesce(func.sum(s.courses), 0),
            func.coalesce(func.sum(s.answers), 0),
            func.avg(s.cgpa),
            func.avg(s.readiness),
        ).select_from(s)
    ).one()
    sizes = db.execute(select(s.semester, func.count()).group_by(s.semester).order_by(s.semester))
    programmes = db.scalars(select(s.programme).distinct().order_by(s.programme)).all()
    return Summary(*row, [(n, c) for n, c in sizes], list(programmes))


def main_account(db: Session) -> User | None:
    """The demo student, who has more in the account than any sample student."""
    return db.scalar(select(User).where(User.email == demo.EMAIL, User.closed_at.is_(None)))


def to_open(db: Session, student_id: uuid.UUID) -> User:
    """Only invented students can be opened, whoever asks."""
    user = db.get(User, student_id)
    allowed = user is not None and (user.email == demo.EMAIL or is_sample(db, user.id))
    if user is None or not allowed or user.closed_at:
        raise NotFound("Student")
    return user
