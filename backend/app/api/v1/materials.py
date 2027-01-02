import uuid
from datetime import UTC, datetime, timedelta
from pathlib import PurePosixPath
from typing import Annotated
from urllib.parse import quote

import jwt
from botocore.exceptions import ClientError
from fastapi import APIRouter, File, Form, Query, UploadFile
from fastapi.responses import StreamingResponse

from app.api.deps import CurrentUser, Db, Limit, Offset
from app.api.v1.schemas import (
    ArchiveOut,
    BatchOut,
    ConsentsBody,
    ConsentsOut,
    LinkOut,
    MaterialOut,
    MaterialPage,
    MaterialPatch,
    PageOut,
    PagePatch,
    SearchHit,
    SearchOut,
)
from app.config import get_settings
from app.db.models import Category, Material, Purpose, Status, UploadBatch
from app.errors import AppError, NotFound
from app.ingestion.archives import clean_path
from app.ingestion.filetypes import CONTENT_TYPES, BadFile, detect
from app.platform import llm, storage
from app.services import academics, access, consents, documents, materials, sources, training

router = APIRouter(tags=["materials"])


def _batch_out(db: Db, batch: UploadBatch) -> BatchOut:
    files = [MaterialOut.model_validate(m) for m in materials.in_batch(db, batch)]
    return BatchOut(
        id=batch.id, name=batch.name, status=batch.status, error=batch.error, files=files
    )


@router.post("/courses/{course_id}/uploads", status_code=202)
def upload(
    course_id: uuid.UUID,
    user: CurrentUser,
    db: Db,
    files: Annotated[list[UploadFile], File()],
    paths: Annotated[list[str] | None, Form()] = None,
    category: Annotated[Category | None, Form()] = None,
) -> list[BatchOut]:
    """Store the files and start reading them. Each ZIP becomes its own batch.

    `paths` optionally gives the folder path of each file, in the same order.
    """
    settings = get_settings()
    academics.get_course(db, user.id, course_id)
    access.require(db, user.id)
    if len(files) > settings.max_batch_files:
        raise AppError(413, "too_many_files", f"Send at most {settings.max_batch_files} files")
    if sum(f.size or 0 for f in files) > settings.max_batch_bytes:
        raise AppError(413, "too_large", "Send at most 500 MB at once")
    if paths is not None and len(paths) != len(files):
        raise AppError(422, "invalid_input", "Each file needs one path")

    def new_batch(name: str, status: Status) -> UploadBatch:
        batch = UploadBatch(
            id=uuid.uuid4(),
            user_id=user.id,
            course_id=course_id,
            name=name[:255],
            category=category,
            status=status,
        )
        db.add(batch)
        db.flush()
        return batch

    zips: list[UploadBatch] = []
    plain: list[Material] = []
    group: UploadBatch | None = None
    for index, file in enumerate(files):
        folder, name = _place(paths[index] if paths else file.filename or "file")
        if name.lower().endswith(".zip"):
            # Each file inside is scanned for viruses when it is unpacked.
            batch = new_batch(name, Status.queued)
            try:
                if detect(name, file.file) != "zip":
                    raise BadFile("The archive is damaged and cannot be opened")
                batch.zip_key = f"{user.id}/{course_id}/zip-{batch.id}/original"
                storage.put(batch.zip_key, file.file)
            except BadFile as problem:
                batch.status, batch.error = Status.rejected, str(problem)
            zips.append(batch)
        else:
            group = group or new_batch(
                name if len(files) == 1 else f"{len(files)} files", Status.ready
            )
            plain.append(materials.add_file(db, group, folder, name, file.file, file.size or 0))
    materials.save_then_queue(db, user.id, plain)
    for batch in zips:
        if batch.status == Status.queued:
            materials.save_then_queue(db, user.id, batch=batch)
    return [_batch_out(db, b) for b in ([group] if group else []) + zips]


def _place(path: str) -> tuple[str, str]:
    try:
        return clean_path(path)
    except BadFile:
        # Browsers send plain names. Anything else keeps only its last part.
        return "", (PurePosixPath(path.replace("\\", "/")).name or "file")[-255:]


@router.get("/uploads/{batch_id}")
def read_upload(batch_id: uuid.UUID, user: CurrentUser, db: Db) -> BatchOut:
    return _batch_out(db, materials.get_batch(db, user.id, batch_id))


@router.get("/courses/{course_id}/materials")
def list_materials(
    course_id: uuid.UUID, user: CurrentUser, db: Db, limit: Limit = 50, offset: Offset = 0
) -> MaterialPage:
    academics.get_course(db, user.id, course_id)
    # Before the files: a ZIP unpacked between the two would show neither itself nor its files, and
    # the page would stop asking.
    archives = [
        ArchiveOut.model_validate(b) for b in materials.open_archives(db, user.id, course_id)
    ]
    rows, total, review = materials.library(db, user.id, course_id, limit, offset)
    reading = materials.progress(rows)
    items = []
    for row in rows:
        item = MaterialOut.model_validate(row)
        item.pages_read, item.pages_total = reading.get(row.id, (None, None))
        item.pages_to_review = review.get(row.id, 0)
        items.append(item)
    return MaterialPage(
        items=items,
        total=total,
        unread=materials.unread(db, user.id, course_id),
        archives=archives,
    )


@router.get("/materials/{material_id}")
def read_material(material_id: uuid.UUID, user: CurrentUser, db: Db) -> MaterialOut:
    material = materials.get(db, user.id, material_id)
    item = MaterialOut.model_validate(material)
    item.review_pages = documents.to_review(db, material)
    item.pages_to_review = len(item.review_pages)
    return item


@router.patch("/materials/{material_id}")
def update_material(
    material_id: uuid.UUID, body: MaterialPatch, user: CurrentUser, db: Db
) -> MaterialOut:
    material = materials.get(db, user.id, material_id)
    material.category = body.category
    db.flush()
    return MaterialOut.model_validate(material)


@router.delete("/materials/{material_id}", status_code=204)
def delete_material(material_id: uuid.UUID, user: CurrentUser, db: Db) -> None:
    material = materials.get(db, user.id, material_id, lock=True)
    prefix = f"{user.id}/{material.course_id}/{material.id}/"
    materials.release_duplicates(db, material)
    sources.forget(db, user.id, material.id)
    db.delete(material)
    materials.clean_files(db, user.id, [prefix])


@router.put("/materials/{material_id}/file", status_code=202)
def replace_file(
    material_id: uuid.UUID, user: CurrentUser, db: Db, file: Annotated[UploadFile, File()]
) -> MaterialOut:
    material = materials.get(db, user.id, material_id, lock=True)
    _, name = _place(file.filename or "file")
    try:
        old = materials.replace(db, material, name, file.file, file.size or 0)
    except BadFile as problem:
        raise AppError(422, "bad_file", str(problem)) from None
    materials.save_then_queue(db, user.id, [material])
    materials.clean_files(db, user.id, [old])
    return MaterialOut.model_validate(material)


@router.post("/materials/{material_id}/retry", status_code=202)
def retry_material(material_id: uuid.UUID, user: CurrentUser, db: Db) -> MaterialOut:
    material = materials.get(db, user.id, material_id, lock=True)
    materials.retry(db, material)
    materials.save_then_queue(db, user.id, [material])
    return MaterialOut.model_validate(material)


@router.get("/materials/{material_id}/pages/{number}")
def read_page(material_id: uuid.UUID, number: int, user: CurrentUser, db: Db) -> PageOut:
    material = materials.get(db, user.id, material_id)
    page = PageOut.model_validate(documents.get_page(db, material, number))
    if page.has_image:
        page.image_url = file_link(material.prefix + f"page-{number}.jpg", "image/jpeg", None)
    return page


@router.patch("/materials/{material_id}/pages/{number}")
def review_page(
    material_id: uuid.UUID, number: int, body: PagePatch, user: CurrentUser, db: Db
) -> PageOut:
    material = materials.get(db, user.id, material_id, lock=True)
    page = documents.get_page(db, material, number)
    documents.review_page(db, material, page, body.text)
    return PageOut.model_validate(page)


@router.post("/materials/{material_id}/link")
def link_to_file(material_id: uuid.UUID, user: CurrentUser, db: Db) -> LinkOut:
    """A link to the original file that works for a few minutes."""
    material = materials.get(db, user.id, material_id)
    if material.kind is None or material.status in (Status.duplicate, Status.rejected):
        raise NotFound("File")
    content_type = CONTENT_TYPES.get(material.kind, "application/octet-stream")
    return LinkOut(url=file_link(material.prefix + "original", content_type, material.name))


def file_link(key: str, content_type: str, name: str | None) -> str:
    settings = get_settings()
    claims = {
        "aud": "file",
        "key": key,
        "type": content_type,
        "name": name,
        "exp": datetime.now(UTC) + timedelta(minutes=settings.file_link_minutes),
    }
    token = jwt.encode(claims, settings.jwt_secret.get_secret_value(), algorithm="HS256")
    return f"{settings.path_prefix}/api/v1/files/{token}"


@router.get("/files/{token}", response_class=StreamingResponse)
def read_file(token: str) -> StreamingResponse:
    """Public, because a browser opens it directly. The signed token is the permission."""
    try:
        claims = jwt.decode(
            token,
            get_settings().jwt_secret.get_secret_value(),
            algorithms=["HS256"],
            audience="file",
            options={"require": ["exp", "aud"]},
        )
        body = storage.open_stream(claims["key"])
    except (jwt.InvalidTokenError, ClientError):
        raise NotFound("File") from None
    # Only these types open in the browser. Everything else is downloaded.
    shown = claims["type"] in CONTENT_TYPES.values()
    disposition = "inline" if shown else "attachment"
    if claims["name"]:
        disposition += f"; filename*=UTF-8''{quote(claims['name'])}"
    return StreamingResponse(
        body.iter_chunks(256 * 1024),
        media_type=claims["type"],
        headers={
            "Content-Disposition": disposition,
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, max-age=300",
        },
    )


@router.get("/courses/{course_id}/search")
def search_course(
    course_id: uuid.UUID,
    user: CurrentUser,
    db: Db,
    q: Annotated[str, Query(min_length=2, max_length=300)],
    limit: Annotated[int, Query(ge=1, le=20)] = 8,
) -> SearchOut:
    academics.get_course(db, user.id, course_id)
    hits = documents.search(db, user.id, course_id, q, limit)
    return SearchOut(
        items=[
            SearchHit(
                chunk_id=h.chunk.id,
                material_id=h.material.id,
                material_name=h.material.name,
                page_no=h.page.page_no,
                page_label=h.page.label,
                needs_review=h.page.needs_review,
                heading=h.chunk.heading,
                text=h.chunk.text,
            )
            for h in hits
        ]
    )


def _consents_out(db: Db, user: CurrentUser) -> ConsentsOut:
    given = consents.active(db, user.id)
    return ConsentsOut(
        handwriting_llm=Purpose.handwriting_llm in given,
        model_training=Purpose.model_training in given,
        course_llm=Purpose.course_llm in given,
        ai_available=llm.is_configured(),
        free_key=not get_settings().gemini_paid,
    )


@router.get("/me/consents")
def read_consents(user: CurrentUser, db: Db) -> ConsentsOut:
    return _consents_out(db, user)


@router.put("/me/consents")
def update_consents(body: ConsentsBody, user: CurrentUser, db: Db) -> ConsentsOut:
    shared = Purpose.model_training in consents.active(db, user.id)
    consents.update(db, user.id, {p: getattr(body, p.value) for p in Purpose})
    found = _consents_out(db, user)
    if found.model_training != shared:
        training.sharing_changed(db, user.id)
    return found
