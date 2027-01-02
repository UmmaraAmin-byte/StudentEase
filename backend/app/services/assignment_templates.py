"""The student's own templates: kept once, and used for every later assignment."""

import io
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from functools import lru_cache

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import AssignmentTemplate, User
from app.errors import AppError, NotFound
from app.ingestion.filetypes import BadFile
from app.platform import storage
from app.services import assignment_file, materials
from app.services.assignment_file import KEYS, LASTING, Reading

MOST = 20


def list_all(db: Session, user_id: uuid.UUID) -> Sequence[AssignmentTemplate]:
    """The one in use comes first."""
    return db.scalars(
        select(AssignmentTemplate)
        .where(AssignmentTemplate.user_id == user_id)
        .order_by(AssignmentTemplate.chosen_at.desc(), AssignmentTemplate.id)
    ).all()


def get(db: Session, user_id: uuid.UUID, template_id: uuid.UUID) -> AssignmentTemplate:
    row = db.scalar(
        select(AssignmentTemplate).where(
            AssignmentTemplate.id == template_id, AssignmentTemplate.user_id == user_id
        )
    )
    if row is None:
        raise NotFound("Template")
    return row


def file(row: AssignmentTemplate) -> bytes:
    """The file never changes, so it is read from the storage once."""
    return _file(row.prefix + "template.docx")


@lru_cache(maxsize=4)
def _file(key: str) -> bytes:
    data: bytes = storage.open_stream(key).read()
    return data


def read(row: AssignmentTemplate) -> Reading:
    return assignment_file.read(file(row), row.start, row.choices)


def add(db: Session, user: User, name: str, data: bytes) -> AssignmentTemplate:
    try:
        assignment_file.check(name, data)
        materials.accept(name, io.BytesIO(data), len(data))
        found = assignment_file.read(data)
    except BadFile as problem:
        raise AppError(422, "bad_file", str(problem), {"file": str(problem)}) from None
    return _save(db, user, name.rsplit(".", 1)[0], data, found, found.sections, found.references)


def add_starter(db: Session, user: User, kind: str) -> AssignmentTemplate:
    name, sections = assignment_file.STARTERS[kind]
    data = assignment_file.starter(kind)
    return _save(db, user, name, data, assignment_file.read(data), sections, True)


def _save(
    db: Session,
    user: User,
    name: str,
    data: bytes,
    found: Reading,
    sections: list[str],
    references: bool,
) -> AssignmentTemplate:
    mine = select(func.count()).where(AssignmentTemplate.user_id == user.id)
    if (db.scalar(mine) or 0) >= MOST:
        raise AppError(409, "too_many", f"You can keep {MOST} templates. Delete one first.")
    profile = {
        "name": user.full_name,
        "university": user.institution or "",
        "programme": user.programme or "",
    }
    details = {key: (found.found(key) or profile.get(key, ""))[:200] for key in LASTING}
    row = AssignmentTemplate(
        id=uuid.uuid4(),
        user_id=user.id,
        name=" ".join(name.split())[:120] or "Template",
        start=found.start,
        choices={},
        details=details,
        sections=sections,
        # Old assignments often have no list of sources. A new one that uses sources needs it.
        with_references=references or len(sections) > 1,
        with_questions=True,
        chosen_at=datetime.now(UTC),
    )
    storage.put(row.prefix + "template.docx", data)
    db.add(row)
    db.flush()
    return row


def change(db: Session, row: AssignmentTemplate, values: dict[str, object]) -> None:
    if values.pop("use", False):
        row.chosen_at = datetime.now(UTC)
    if "start" in values and values["start"] != row.start:
        # The lines get other numbers, so what was said about them no longer fits.
        row.choices = {}
        values.pop("choices", None)
    for name, value in values.items():
        setattr(row, name, value)
    db.flush()


def in_use(db: Session, user: User) -> AssignmentTemplate:
    """The template for the next assignment. Without one, the student gets a plain one."""
    return next(iter(list_all(db, user.id)), None) or add_starter(db, user, "assignment")


def remove(db: Session, row: AssignmentTemplate) -> None:
    db.delete(row)
    materials.clean_files(db, row.user_id, [row.prefix])


def empty_details(row: AssignmentTemplate, values: dict[str, str]) -> list[str]:
    """Facts that the cover asks for and that nobody filled in."""
    wanted = {slot.key for line in read(row).lines for slot in line.slots}
    return [key for key in KEYS if key in wanted and not values.get(key)]
