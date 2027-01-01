"""Everything we hold about a student: to take away, or to delete."""

import enum
import io
import json
import logging
import uuid
import zipfile
from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, delete, inspect, select
from sqlalchemy.orm import Session

from app.db.models import (
    Assessment,
    AssessmentItem,
    Base,
    Consent,
    EmailLink,
    Question,
    RefreshToken,
    Stage,
    TrainingInteraction,
    User,
)
from app.errors import AppError
from app.platform import security, storage

log = logging.getLogger("examready")
# Secrets, and columns that only the search needs. A passage can be found in its page.
LEFT_OUT_TABLES = {RefreshToken.__tablename__, EmailLink.__tablename__, "document_chunks"}
LEFT_OUT = {"password_hash", "user_id"}

README = """Your data from ExamReady AI.

data.json   Everything the app stores about you, one list for each kind of record.
files/      The documents you uploaded, and the page pictures made from them, by course.

Left out: your password, which we store only as a one-way hash, your login sessions, and the
search index, which repeats the text of your pages. Questions of a test appear when it is finished.
"""


def _plain(value: Any) -> Any:
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, enum.Enum):
        return value.value
    return value


def _row(row: Base) -> dict[str, Any]:
    columns = inspect(type(row)).column_attrs
    return {c.key: _plain(getattr(row, c.key)) for c in columns if c.key not in LEFT_OUT}


def collect(db: Session, user: User) -> dict[str, Any]:
    """Every table with an owner is included, so a new one cannot be forgotten."""
    found: dict[str, Any] = {"exported_at": datetime.now(UTC).isoformat(), "profile": _row(user)}
    for mapper in sorted(Base.registry.mappers, key=lambda m: m.class_.__tablename__):
        table = mapper.class_
        if "user_id" not in mapper.columns or table.__tablename__ in LEFT_OUT_TABLES:
            continue
        query = select(table).where(table.user_id == user.id)
        if table is Question:
            # A question holds its answer, so one that is still to come stays out.
            query = query.where(table.id.in_(_seen(user.id)))
        rows = db.scalars(query)
        found[table.__tablename__] = [_row(r) for r in rows]
    keys = select(Consent.id).where(Consent.user_id == user.id)
    shared = db.scalars(
        select(TrainingInteraction).where(TrainingInteraction.student_key.in_(keys))
    )
    found[TrainingInteraction.__tablename__] = [_row(r) for r in shared]
    return found


def _seen(user_id: uuid.UUID) -> Select[uuid.UUID]:
    return (
        select(AssessmentItem.question_id)
        .join(Assessment, Assessment.id == AssessmentItem.assessment_id)
        .where(Assessment.user_id == user_id, Assessment.stage == Stage.finished)
    )


class _Pipe(io.RawIOBase):
    """Hands on what the ZIP writer produces, so no large file is ever held as a whole."""

    def __init__(self) -> None:
        self.parts: list[bytes] = []

    def writable(self) -> bool:
        return True

    def write(self, data: Any) -> int:
        self.parts.append(bytes(data))
        return len(data)

    def take(self) -> bytes:
        done, self.parts = b"".join(self.parts), []
        return done


def pack(data: dict[str, Any], user_id: uuid.UUID) -> Iterator[bytes]:
    pipe = _Pipe()
    with zipfile.ZipFile(pipe, "w", zipfile.ZIP_DEFLATED) as target:
        target.writestr("README.txt", README)
        target.writestr("data.json", json.dumps(data, indent=1, ensure_ascii=False))
        yield pipe.take()
        prefix = f"{user_id}/"
        for key in storage.list_keys(prefix):
            with target.open(f"files/{key.removeprefix(prefix)}", "w", force_zip64=True) as entry:
                for part in storage.open_stream(key).iter_chunks(256 * 1024):
                    entry.write(part)
                    yield pipe.take()
    yield pipe.take()


def remove(db: Session, user: User, password: str) -> None:
    """Delete the student with everything that belongs to them. It cannot be undone."""
    if not security.check_password(password, user.password_hash):
        message = "This password is not correct"
        raise AppError(422, "wrong_password", message, {"password": message})
    erase(db, user)


def erase(db: Session, user: User) -> None:
    from app.agents import runs
    from app.workers import tasks

    user_id = user.id
    states = runs.ids(db, user_id)
    keys = select(Consent.id).where(Consent.user_id == user_id)
    db.execute(delete(TrainingInteraction).where(TrainingInteraction.student_key.in_(keys)))
    # The database deletes every other row together with the student.
    db.execute(delete(User).where(User.id == user_id))
    db.commit()
    runs.forget(states)
    try:
        tasks.delete_student_files.delay(str(user_id))
    except tasks.QUEUE_ERRORS:
        storage.delete_student(user_id)
