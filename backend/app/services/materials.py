"""Uploads and the document library."""

import hashlib
import logging
import re
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import BinaryIO

import redis
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Category, Material, Page, Status, UploadBatch
from app.db.session import act_as
from app.errors import AppError, NotFound
from app.ingestion.filetypes import BadFile, detect
from app.platform import storage, virus_scan
from app.platform.store import get_redis
from app.services import sources

log = logging.getLogger("examready")
STUCK_AFTER = timedelta(minutes=30)

_HINTS = [
    (Category.syllabus, r"syllabus|course.?outline|curriculum"),
    (Category.past_paper, r"past|previous|mid.?term|final.?(exam|paper)|question.?paper|exam"),
    (Category.assignment, r"assignment|homework|\bhw\b|problem.?set"),
    (Category.lab_manual, r"\blab"),
    (Category.handwritten, r"hand.?written|my.?notes"),
    (Category.lecture, r"lecture|\blec|slides?|week|chapter.*\.pptx?$"),
    (Category.textbook, r"book|edition|\bed\d"),
]


def guess_category(folder: str, name: str) -> Category:
    text = re.sub(r"[_\-]+", " ", f"{folder}/{name}".lower())
    return next((c for c, pattern in _HINTS if re.search(pattern, text)), Category.other)


def add_file(
    db: Session,
    batch: UploadBatch,
    folder: str,
    name: str,
    content: BinaryIO | None,
    size: int,
) -> Material:
    """Check and store one file. A refused file still gets a row, so the student sees why."""
    material = Material(
        id=uuid.uuid4(),
        version=uuid.uuid4(),
        user_id=batch.user_id,
        course_id=batch.course_id,
        batch_id=batch.id,
        folder=folder,
        name=name,
        size=size,
        category=batch.category or guess_category(folder, name),
        status=Status.queued,
    )
    db.add(material)
    _take_in(db, material, content)
    db.flush()
    return material


def _take_in(db: Session, material: Material, content: BinaryIO | None) -> None:
    try:
        material.kind = accept(material.name, content, material.size)
    except BadFile as problem:
        material.status, material.error = Status.rejected, str(problem)
        return
    assert content is not None  # noqa: S101 - accept() refuses a missing file
    digest = hashlib.sha256()
    while part := content.read(1024 * 1024):
        digest.update(part)
    material.sha256 = digest.hexdigest()
    content.seek(0)
    original = db.scalar(
        select(Material)
        .where(
            Material.course_id == material.course_id,
            Material.user_id == material.user_id,
            Material.sha256 == material.sha256,
            Material.id != material.id,
            Material.status != Status.duplicate,
        )
        .limit(1)
    )
    if original:
        material.status, material.duplicate_of = Status.duplicate, original.id
        material.error = f"Same content as {original.name}"[:300]
        return
    storage.put(material.prefix + "original", content)


def accept(name: str, content: BinaryIO | None, size: int) -> str:
    limit = get_settings().max_file_bytes
    if content is None or size > limit:
        raise BadFile(f"The file is larger than {limit // 1024 // 1024} MB")
    kind = detect(name, content)
    if kind == "zip":
        raise BadFile("An archive inside another archive is not supported")
    _refuse_virus(content)
    return kind


def _refuse_virus(content: BinaryIO) -> None:
    try:
        infected = virus_scan.is_infected(content)
    except virus_scan.ScanUnavailable:
        raise BadFile("The file could not be checked for viruses. Upload it again later.") from None
    if infected:
        raise BadFile("The virus scanner refused this file")


def get(db: Session, user_id: uuid.UUID, material_id: uuid.UUID, lock: bool = False) -> Material:
    query = select(Material).where(Material.id == material_id, Material.user_id == user_id)
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise NotFound("Document")
    return row


def get_batch(db: Session, user_id: uuid.UUID, batch_id: uuid.UUID) -> UploadBatch:
    row = db.scalar(
        select(UploadBatch).where(UploadBatch.id == batch_id, UploadBatch.user_id == user_id)
    )
    if row is None:
        raise NotFound("Upload")
    return row


def in_batch(db: Session, batch: UploadBatch) -> Sequence[Material]:
    return db.scalars(
        select(Material)
        .where(Material.batch_id == batch.id, Material.user_id == batch.user_id)
        .order_by(Material.folder, Material.name)
    ).all()


def tell_progress(material_id: uuid.UUID, file: Path) -> None:
    """Keep "pages done/all pages" for a short time. It is only shown, so losing it is fine."""
    try:
        get_redis().set(f"reading:{material_id}", file.read_text(), ex=60)
    except (OSError, redis.RedisError):
        return


def progress(rows: Sequence[Material]) -> dict[uuid.UUID, tuple[int, int]]:
    ids = [m.id for m in rows if m.status == Status.processing]
    if not ids:
        return {}
    try:
        found = get_redis().mget([f"reading:{i}" for i in ids])
    except redis.RedisError:
        return {}
    pairs = [(i, value.decode().split("/")) for i, value in zip(ids, found, strict=True) if value]  # type: ignore[union-attr, arg-type]
    return {i: (int(done), int(total)) for i, (done, total) in pairs}


def unread(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> int:
    """How many documents of the course are waiting or being read."""
    return (
        db.scalar(
            select(func.count()).where(
                Material.user_id == user_id,
                Material.course_id == course_id,
                Material.status.in_((Status.queued, Status.processing)),
            )
        )
        or 0
    )


def open_archives(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> Sequence[UploadBatch]:
    return db.scalars(
        select(UploadBatch)
        .where(
            UploadBatch.user_id == user_id,
            UploadBatch.course_id == course_id,
            UploadBatch.status != Status.ready,
            UploadBatch.created_at > datetime.now(UTC) - timedelta(days=1),
        )
        .order_by(UploadBatch.created_at.desc())
    ).all()


def library(
    db: Session, user_id: uuid.UUID, course_id: uuid.UUID, limit: int, offset: int
) -> tuple[Sequence[Material], int, dict[uuid.UUID, int]]:
    """Documents, how many there are, and the number of pages to check in each."""
    owned = select(Material).where(Material.user_id == user_id, Material.course_id == course_id)
    total = db.scalar(select(func.count()).select_from(owned.subquery())) or 0
    rows = db.scalars(
        owned.order_by(Material.folder, Material.name, Material.id).limit(limit).offset(offset)
    ).all()
    counts = db.execute(
        select(Page.material_id, func.count())
        .where(
            Page.user_id == user_id, Page.needs_review, Page.material_id.in_([r.id for r in rows])
        )
        .group_by(Page.material_id)
    )
    return rows, total, {row[0]: row[1] for row in counts}


def replace(db: Session, material: Material, name: str, content: BinaryIO, size: int) -> str:
    """Put a new file in place of the old one. Returns the old storage prefix, to delete."""
    accept(name, content, size)  # refuse before anything changes
    old = material.prefix
    material.version = uuid.uuid4()
    material.name, material.size, material.duplicate_of = name, size, None
    set_status(material, Status.queued)
    release_duplicates(db, material)
    _take_in(db, material, content)
    _drop_pages(db, material)
    db.flush()
    return old


def release_duplicates(db: Session, material: Material) -> None:
    """Copies were never stored, so they are of no use once the original is gone."""
    db.execute(
        update(Material)
        .where(Material.duplicate_of == material.id, Material.user_id == material.user_id)
        .values(
            status=Status.rejected,
            duplicate_of=None,
            error="The document that this was a copy of is gone. Upload this file again.",
        )
    )


def _drop_pages(db: Session, material: Material) -> None:
    sources.forget(db, material.user_id, material.id)
    for page in db.scalars(
        select(Page).where(Page.material_id == material.id, Page.user_id == material.user_id)
    ):
        db.delete(page)
    material.page_count = 0


def end_stuck(db: Session, user_id: uuid.UUID) -> None:
    """A worker that died cannot say so. After a while the student must be able to try again."""
    db.execute(
        update(Material)
        .where(
            Material.user_id == user_id,
            Material.status == Status.processing,
            Material.status_at < datetime.now(UTC) - STUCK_AFTER,
        )
        .values(status=Status.failed, status_at=func.now(), error="Processing stopped. Try again.")
    )


def retry(db: Session, material: Material) -> None:
    stuck = (
        material.status in (Status.queued, Status.processing)
        and material.status_at < datetime.now(UTC) - STUCK_AFTER
    )
    # A page keeps a note when better reading was not possible at the time.
    could_improve = material.status == Status.ready and db.scalar(
        select(Page.id)
        .where(
            Page.material_id == material.id,
            Page.user_id == material.user_id,
            Page.note.is_not(None),
        )
        .limit(1)
    )
    if material.status != Status.failed and not stuck and not could_improve:
        raise AppError(409, "not_failed", "This document does not need to be read again")
    set_status(material, Status.queued)


def set_status(material: Material, status: Status, error: str | None = None) -> None:
    material.status, material.error = status, error
    material.status_at = datetime.now(UTC)


def save_then_queue(
    db: Session,
    user_id: uuid.UUID,
    materials: Sequence[Material] = (),
    batch: UploadBatch | None = None,
) -> None:
    """Save first, so a worker can never look for a row that is not there yet."""
    from app.workers import tasks

    db.commit()
    act_as(db, user_id)
    # Small files first, so that there is soon something to work with.
    waiting = sorted((m for m in materials if m.status == Status.queued), key=lambda m: m.size)
    try:
        if batch:
            tasks.unpack_zip.delay(str(user_id), str(batch.id))
        for material in waiting:
            tasks.process_material.delay(str(user_id), str(material.id), str(material.version))
    except tasks.QUEUE_ERRORS:
        log.exception("The job queue is not reachable")
        message = "Processing could not start. Try again."
        for material in waiting:
            set_status(material, Status.failed, message)
        if batch:
            batch.status, batch.error = (
                Status.failed,
                "Processing could not start. Upload it again.",
            )
        db.flush()


def clean_files(db: Session, user_id: uuid.UUID, prefixes: list[str]) -> None:
    """Save the deletion, then remove the files in the background."""
    from app.workers import tasks

    db.commit()
    act_as(db, user_id)
    for prefix in prefixes:
        try:
            tasks.delete_files.delay(prefix)
        except tasks.QUEUE_ERRORS:
            log.error("Files were not deleted, prefix=%s", prefix)
