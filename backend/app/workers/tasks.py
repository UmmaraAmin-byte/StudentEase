"""Background jobs. Each one can run twice without harm, because a crashed worker's job is
given to another worker."""

import json
import logging
import os
import subprocess  # noqa: S404
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

import redis
from botocore.exceptions import BotoCoreError, ClientError
from celery import Celery
from celery.signals import beat_embedded_init, worker_ready
from kombu import Queue
from kombu.exceptions import OperationalError as QueueError
from sqlalchemy import delete, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app import demo
from app.agents import runs
from app.config import get_settings
from app.db.models import (
    Assignment,
    Category,
    DraftStage,
    LinkPurpose,
    Material,
    Page,
    Purpose,
    ReadMethod,
    RunStatus,
    Stage,
    Status,
    UploadBatch,
    User,
)
from app.db.session import act_as, get_engine
from app.errors import AppError
from app.ingestion import archives
from app.ingestion.chunking import split_page
from app.ingestion.filetypes import BadFile
from app.ingestion.pages import PROGRESS, Block, ExtractedPage, Extraction, page_text, parse_text
from app.platform import counters, llm, storage
from app.platform.store import get_redis
from app.services import (
    assessments,
    assignments,
    consents,
    documents,
    email_links,
    mastery,
    materials,
    operations,
    payments,
    plans,
    readiness,
    topic_builder,
    topics,
    training,
)

log = logging.getLogger("examready")
QUEUE_ERRORS = (QueueError, redis.RedisError)
TEMPORARY = (ClientError, BotoCoreError, OperationalError, redis.RedisError)

HOUSEKEEPING = float(get_settings().housekeeping_seconds)

celery_app = Celery("examready", broker=get_settings().redis_url)
celery_app.conf.update(
    task_ignore_result=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    # Longer than the longest job, or Redis would hand a running job to a second worker.
    broker_transport_options={"visibility_timeout": 3600, "socket_timeout": 5},
    task_publish_retry=False,
    # Reading files can take an hour for a whole course. A topic map or a test must not wait for
    # that, so files have their own queue. A worker that is not told otherwise serves both.
    task_queues=[Queue(name) for name in operations.QUEUES],
    task_default_queue=operations.QUEUES[0],
    task_routes={"app.workers.tasks.process_material": {"queue": operations.QUEUES[1]}},
    beat_schedule={
        "plans": {"task": "app.workers.tasks.check_all_plans", "schedule": 3600.0},
        "stuck": {"task": "app.workers.tasks.end_stuck_files", "schedule": HOUSEKEEPING},
        "watch": {"task": "app.workers.tasks.watch", "schedule": 120.0},
        "payments": {"task": "app.workers.tasks.check_payments", "schedule": 5 * HOUSEKEEPING},
    },
    # The times are kept in memory. By default Celery saves them in a small SQLite file, and when
    # that file could not be locked once, no scheduled job ran again until the next restart.
    beat_scheduler="celery.beat:Scheduler",
)


@worker_ready.connect
def _started(**_: object) -> None:
    operations.worker_is_alive()
    try:
        resume_lost_jobs()
    except TEMPORARY + QUEUE_ERRORS:
        log.exception("Interrupted jobs were not looked for")


@beat_embedded_init.connect
def _schedule_started(**_: object) -> None:
    """Missed tasks move right after a start. A computer may never be on for a whole hour."""
    try:
        check_all_plans.delay()
    except QUEUE_ERRORS:
        log.exception("The plans are checked in an hour")


def resume_lost_jobs() -> int:
    """After a restart of the computer, jobs that were cut off start again at once.

    The queue alone would wait for its visibility timeout. Every job may safely run twice.
    """
    with celery_app.connection_for_read() as connection:
        channel: Any = connection.default_channel
        taken = channel.client.hgetall(channel.unacked_key)
        if not taken:
            return 0
        # Read after the list above, so a job that was taken meanwhile is not touched.
        inspect = celery_app.control.inspect(timeout=3)
        running = {
            job.get("request", job)["id"]
            for answer in (inspect.active(), inspect.reserved(), inspect.scheduled())
            for jobs in (answer or {}).values()
            for job in jobs
        }
        lost = [
            tag for tag, job in taken.items() if json.loads(job)[0]["headers"]["id"] not in running
        ]
        for tag in lost:
            channel.qos.restore_by_tag(tag.decode() if isinstance(tag, bytes) else tag)
    if lost:
        log.warning("Interrupted jobs start again: %d", len(lost))
    return len(lost)


def _own_session(user_id: str) -> Session:
    db = Session(get_engine(), expire_on_commit=False)
    act_as(db, uuid.UUID(user_id))
    return db


@celery_app.task(bind=True, max_retries=3)
def unpack_zip(self, user_id: str, batch_id: str) -> None:  # type: ignore[no-untyped-def]
    try:
        with _own_session(user_id) as db:
            batch = db.scalar(
                select(UploadBatch).where(UploadBatch.id == uuid.UUID(batch_id)).with_for_update()
            )
            if batch is None or batch.status != Status.queued or batch.zip_key is None:
                return
            key = batch.zip_key
            added: list[Material] = []
            stored: list[str] = []
            try:
                with tempfile.TemporaryFile() as file, db.begin_nested():
                    for part in storage.open_stream(key).iter_chunks(1024 * 1024):
                        file.write(part)
                    for folder, name, content in archives.unpack(file):
                        size = content.seek(0, 2) if content else 0
                        if content:
                            content.seek(0)
                        added.append(materials.add_file(db, batch, folder, name, content, size))
                        stored.append(added[-1].prefix)
                batch.status = Status.ready
            except Exception as problem:
                # Nothing is kept from an archive that was refused or could not be finished.
                for prefix in stored:
                    storage.delete_prefix(prefix)
                if not isinstance(problem, BadFile):
                    raise
                added = []
                batch.status, batch.error = Status.rejected, str(problem)
            batch.zip_key = None
            materials.save_then_queue(db, uuid.UUID(user_id), added)
            db.commit()
        storage.delete_prefix(key)
    except TEMPORARY as error:
        if self.request.retries < self.max_retries:
            raise self.retry(exc=error, countdown=10 * 4**self.request.retries) from error
        with _own_session(user_id) as db:
            batch = db.get(UploadBatch, uuid.UUID(batch_id))
            if batch:
                batch.status = Status.failed
                batch.error = "The archive could not be unpacked. Upload it again."
            db.commit()


@celery_app.task(bind=True, max_retries=3)
def process_material(self, user_id: str, material_id: str, version: str) -> None:  # type: ignore[no-untyped-def]
    job = (user_id, material_id, version)
    try:
        started = _set_status(*job, Status.processing)
        if started is None:
            return
        with tempfile.TemporaryDirectory() as folder:
            pages = _extract(started, Path(folder))
            _save(job, pages, Path(folder))
    except BadFile as problem:
        _set_status(*job, Status.rejected, str(problem))
    except TEMPORARY as error:
        if self.request.retries < self.max_retries:
            _try_set_queued(job)
            raise self.retry(exc=error, countdown=10 * 4**self.request.retries) from error
        _set_status(*job, Status.failed, "Processing failed. Try again.")
    except Exception:
        # The document's name and text stay out of the log.
        counters.add("files_failed")
        log.exception("Processing failed, material=%s", material_id)
        _set_status(*job, Status.failed, "Processing failed. Try again.")


def _try_set_queued(job: tuple[str, str, str]) -> None:
    try:
        _set_status(*job, Status.queued)
    except TEMPORARY:
        log.warning("The database is not reachable, material=%s", job[1])


def _set_status(
    user_id: str, material_id: str, version: str, status: Status, error: str | None = None
) -> Material | None:
    """Returns None if the document was deleted, replaced or already finished."""
    with _own_session(user_id) as db:
        material = db.get(Material, uuid.UUID(material_id), with_for_update=True)
        if material is None or str(material.version) != version or material.status == Status.ready:
            return None
        materials.set_status(material, status, error)
        db.commit()
        return material


def _extract(material: Material, folder: Path) -> list[ExtractedPage]:
    # The file gets a neutral name, because its real one comes from outside.
    source = folder / f"source.{material.kind}"
    storage.download(material.prefix + "original", str(source))
    # A clean environment: no database password, storage key or LLM key.
    env = {"PATH": os.environ["PATH"], "HOME": str(folder), "LANG": "C.UTF-8"}
    command = [sys.executable, "-m", "app.ingestion.extract"]
    memory = get_settings().extract_memory_mb * 1024**2
    command += [str(source), str(material.kind), str(folder), str(memory)]
    root = Path(__file__).parents[2]
    process = subprocess.Popen(  # noqa: S603
        command,
        env=env,
        cwd=root,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    end = time.monotonic() + get_settings().extract_timeout
    try:
        while True:
            try:
                process.wait(min(1, max(0.01, end - time.monotonic())))
                break
            except subprocess.TimeoutExpired:
                materials.tell_progress(material.id, folder / PROGRESS)
            if time.monotonic() > end:
                raise BadFile("The document took too long to read. Split it into parts.")
    finally:
        # Also ends LibreOffice, which is a child of this process.
        try:
            os.killpg(process.pid, 9)
        except ProcessLookupError:
            pass
        process.wait()
    result = folder / "result.json"
    if not result.exists():
        raise BadFile("The document could not be read. It may be damaged.")
    extraction = Extraction.model_validate_json(result.read_text())
    if extraction.problem:
        raise BadFile(extraction.problem)
    if not extraction.pages:
        raise BadFile("The document has no content")
    return extraction.pages


def _save(job: tuple[str, str, str], extracted: list[ExtractedPage], folder: Path) -> None:
    user_id, material_id, version = job
    with _own_session(user_id) as db:
        material = db.get(Material, uuid.UUID(material_id))
        if material is None or str(material.version) != version:
            return
        may_send = Purpose.handwriting_llm in consents.active(db, material.user_id)
        prefix, category = material.prefix, material.category

    # Slow work happens here, with no database transaction open.
    rows: list[tuple[Page, list[Block]]] = []
    heading: str | None = None
    for number, item in enumerate(extracted, 1):
        page, blocks = _build_page(user_id, material_id, number, item, category, may_send, folder)
        page.heading_before = heading
        _, heading = split_page(blocks, heading)
        rows.append((page, blocks))
        if item.image:
            storage.put(
                f"{prefix}page-{number}.jpg", (folder / item.image).read_bytes(), "image/jpeg"
            )

    with _own_session(user_id) as db:
        material = db.get(Material, uuid.UUID(material_id), with_for_update=True)
        if material is None or str(material.version) != version or material.status == Status.ready:
            if material is None or str(material.version) != version:
                storage.delete_prefix(prefix)
            return
        # A page that the student corrected is never replaced by a machine reading.
        corrected = {
            page.page_no: page.text
            for page in db.scalars(
                select(Page).where(
                    Page.material_id == material.id, Page.method == ReadMethod.corrected
                )
            )
        }
        for i, (page, _) in enumerate(rows):
            if page.page_no in corrected:
                page.text, page.method = corrected[page.page_no], ReadMethod.corrected
                page.confidence, page.needs_review, page.unsure, page.note = None, False, [], None
                rows[i] = (page, parse_text(page.text))
        db.execute(delete(Page).where(Page.material_id == material.id))
        db.add_all(page for page, _ in rows)
        db.flush()
        documents.index_pages(db, material, rows)
        material.page_count = len(rows)
        materials.set_status(material, Status.ready)
        db.commit()


HANDWRITING_BELOW = 0.75


def _build_page(
    user_id: str,
    material_id: str,
    number: int,
    item: ExtractedPage,
    category: Category,
    may_send: bool,
    folder: Path,
) -> tuple[Page, list[Block]]:
    blocks, method = item.blocks, ReadMethod(item.method)
    confidence, unsure, note = item.confidence, item.unsure, None
    handwritten = item.method == "ocr" and (
        category == Category.handwritten or (item.confidence or 0) < HANDWRITING_BELOW
    )
    if handwritten and item.image:
        lines, note = _read_handwriting(user_id, may_send, folder / item.image)
        if lines is not None:
            blocks = parse_text("\n".join(line.text for line in lines))
            method = ReadMethod.handwriting
            unsure = [line.text for line in lines if not line.sure]
            confidence = round(1 - len(unsure) / len(lines), 3) if lines else 0
    page = Page(
        id=uuid.uuid4(),
        user_id=uuid.UUID(user_id),
        material_id=uuid.UUID(material_id),
        page_no=number,
        label=item.label,
        text=page_text(blocks),
        method=method,
        confidence=confidence,
        unsure=unsure,
        needs_review=handwritten or bool(unsure),
        note=note,
        figures=item.figures,
        has_image=item.image is not None,
    )
    return page, blocks


def _read_handwriting(
    user_id: str, may_send: bool, image: Path
) -> tuple[list[llm.Line] | None, str | None]:
    if not llm.is_configured():
        return None, "Handwriting reading is not set up, so basic text recognition was used."
    if not may_send:
        return None, (
            "This looks handwritten. Allow handwriting reading in your profile, then choose "
            "Read again."
        )
    if not _within_daily_pages(user_id):
        return None, "The daily limit for handwriting was reached, so basic recognition was used."
    try:
        return llm.read_handwriting(image.read_bytes()), None
    except llm.LlmUnavailable as error:
        log.warning("Handwriting reading failed: %s", error)
        return None, "Handwriting reading did not respond, so basic text recognition was used."


def _within_daily_pages(user_id: str) -> bool:
    key = f"handwriting:{user_id}"
    with get_redis().pipeline() as pipe:
        pipe.set(key, 0, ex=86400, nx=True)
        pipe.incr(key)
        used = pipe.execute()[1]
    return used <= get_settings().handwriting_pages_per_day


@celery_app.task(bind=True, max_retries=2)
def build_map(self, user_id: str, course_id: str) -> None:  # type: ignore[no-untyped-def]
    owner, course = uuid.UUID(user_id), uuid.UUID(course_id)

    def finish(status: Status, error: str | None = None) -> None:
        with _own_session(user_id) as db:
            row = topics.find_map(db, owner, course)
            if row:
                topics.set_status(row, status, error)
                db.commit()

    try:
        finish(Status.processing)
        with _own_session(user_id) as db:
            draft = topic_builder.build(db, owner, course)
        with _own_session(user_id) as db:
            row = topics.find_map(db, owner, course)
            if row is None:  # the course was deleted
                return
            topics.save(db, row, draft)
            db.commit()
    except topic_builder.NothingToRead:
        finish(Status.failed, "No topics were found. Upload a syllabus, or add topics yourself.")
    except llm.DailyLimitReached:
        finish(Status.failed, "Today's AI limit is used up. Try again tomorrow.")
    except llm.LlmUnavailable as error:
        log.warning("The topic map was not built: %s", error)
        finish(Status.failed, "The AI service is busy or its free limit is used up. Try later.")
    except TEMPORARY as error:
        if self.request.retries < self.max_retries:
            raise self.retry(exc=error, countdown=30) from error
        finish(Status.failed, "The map could not be built. Try again.")
    except Exception:
        counters.add("jobs_failed")
        log.exception("The topic map was not built, course=%s", course_id)
        finish(Status.failed, "The map could not be built. Try again.")


def _run_test_job(self, user_id: str, assessment_id: str, job, stage: Stage | None) -> None:  # type: ignore[no-untyped-def]
    """Run one step of a test. If it cannot be finished, the student sees why and can try again."""
    owner, assessment = uuid.UUID(user_id), uuid.UUID(assessment_id)
    try:
        with _own_session(user_id) as db:
            job(db, owner, assessment)
            db.commit()
        return
    except AppError as problem:
        note = problem.message
    except llm.DailyLimitReached:
        note = "Today's AI limit is used up. Try again tomorrow."
    except llm.LlmUnavailable as error:
        log.warning("The AI service did not answer, test=%s: %s", assessment_id, error)
        note = "The AI service is busy or its free limit is used up. Try again later."
    except TEMPORARY as error:
        if self.request.retries < self.max_retries:
            raise self.retry(exc=error, countdown=30) from error
        note = "Something went wrong on our side. Try again."
    except Exception:
        counters.add("jobs_failed")
        log.exception("A test job failed, test=%s", assessment_id)
        note = "Something went wrong on our side. Try again."
    with _own_session(user_id) as db:
        row = assessments.find(db, owner, assessment, lock=True)
        if row:
            assessments.set_stage(row, stage or row.stage, note)
        db.commit()


@celery_app.task(bind=True, max_retries=2)
def prepare_assessment(self, user_id: str, assessment_id: str) -> None:  # type: ignore[no-untyped-def]
    _run_test_job(self, user_id, assessment_id, assessments.prepare, Stage.failed)


@celery_app.task(bind=True, max_retries=2)
def mark_assessment(self, user_id: str, assessment_id: str) -> None:  # type: ignore[no-untyped-def]
    _run_test_job(self, user_id, assessment_id, assessments.mark_rest, None)


@celery_app.task(bind=True, max_retries=2)
def draft_assignment(self, user_id: str, assignment_id: str) -> None:  # type: ignore[no-untyped-def]
    owner, assignment = uuid.UUID(user_id), uuid.UUID(assignment_id)
    try:
        with _own_session(user_id) as db:
            assignments.prepare(db, owner, assignment)
            db.commit()
        return
    except AppError as problem:
        note = problem.message
    except llm.DailyLimitReached:
        note = "Today's AI limit is used up. Try again tomorrow."
    except llm.LlmUnavailable as error:
        log.warning("The AI service did not answer, assignment=%s: %s", assignment_id, error)
        note = "The AI service is busy or its free limit is used up. Try again later."
    except TEMPORARY as error:
        if self.request.retries < self.max_retries:
            raise self.retry(exc=error, countdown=30) from error
        note = "Something went wrong on our side. Try again."
    except Exception:
        counters.add("jobs_failed")
        log.exception("An assignment was not drafted, assignment=%s", assignment_id)
        note = "Something went wrong on our side. Try again."
    with _own_session(user_id) as db:
        row = db.get(Assignment, assignment, with_for_update=True)
        if row:
            assignments.set_stage(row, DraftStage.failed, note)
        db.commit()


@celery_app.task
def make_pdf(key: str, pdf: str, state: str) -> None:
    """Turn a Word file into a PDF, in a process that has no passwords or keys."""
    try:
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            storage.download(key, str(folder / "source.docx"))
            env = {"PATH": os.environ["PATH"], "HOME": name, "LANG": "C.UTF-8"}
            memory = get_settings().extract_memory_mb * 1024**2
            command = [sys.executable, "-m", "app.ingestion.to_pdf", name, str(memory)]
            process = subprocess.Popen(  # noqa: S603
                command,
                env=env,
                cwd=Path(__file__).parents[2],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            try:
                process.wait(150)
            finally:
                # Also ends LibreOffice, which is a child of this process.
                try:
                    os.killpg(process.pid, 9)
                except ProcessLookupError:
                    pass
                process.wait()
            storage.put(pdf, (folder / "source.pdf").read_bytes(), "application/pdf")
        get_redis().delete(state)
    except Exception:
        counters.add("jobs_failed")
        log.exception("A PDF was not made")
        get_redis().set(state, "failed", ex=60)


@celery_app.task(bind=True, max_retries=5)
def end_assessment(self, user_id: str, assessment_id: str) -> None:  # type: ignore[no-untyped-def]
    """Ends an exam at its deadline, even if the browser is closed."""
    try:
        with _own_session(user_id) as db:
            row = assessments.find(db, uuid.UUID(user_id), uuid.UUID(assessment_id), lock=True)
            if row:
                assessments.end_if_over(db, row)
            db.commit()
    except TEMPORARY as error:
        raise self.retry(exc=error, countdown=30) from error


@celery_app.task(bind=True, max_retries=5)
def update_mastery(self, user_id: str, course_id: str) -> None:  # type: ignore[no-untyped-def]
    """Can run again at any time: it always starts from the saved answers."""
    try:
        with _own_session(user_id) as db:
            shared = mastery.share_for_training(db, uuid.UUID(user_id))
            db.commit()
        with _own_session(user_id) as db:
            changed = mastery.update(db, uuid.UUID(user_id), uuid.UUID(course_id))
            readiness.save(db, uuid.UUID(user_id), uuid.UUID(course_id))
            db.commit()
        if changed:
            with _own_session(user_id) as db:
                runs.after_results(db, uuid.UUID(user_id), uuid.UUID(course_id))
                db.commit()
        if shared:
            check_training.delay()
    except (*TEMPORARY, mastery.PredictionUnavailable) as error:
        # Until it works again, the student sees the last value with its date.
        raise self.retry(exc=error, countdown=30 * 4**self.request.retries) from error


@celery_app.task(bind=True, max_retries=3)
def check_training(self) -> None:  # type: ignore[no-untyped-def]
    """Trains the model again if there is enough new to learn from."""
    try:
        with Session(get_engine(), expire_on_commit=False) as db:
            changed = training.train_if_due(db)
            students = plans.everyone(db) if changed else []
        for user_id in students:
            refresh_predictions.delay(str(user_id))
    except (*TEMPORARY, mastery.PredictionUnavailable) as error:
        raise self.retry(exc=error, countdown=60 * 4**self.request.retries) from error


@celery_app.task(bind=True, max_retries=3)
def refresh_predictions(self, user_id: str) -> None:  # type: ignore[no-untyped-def]
    """Another model is in use, so every estimate of the student is made again."""
    try:
        with _own_session(user_id) as db:
            courses = mastery.estimated_courses(db, uuid.UUID(user_id))
        for course_id in courses:
            with _own_session(user_id) as db:
                if mastery.update(db, uuid.UUID(user_id), course_id):
                    readiness.save(db, uuid.UUID(user_id), course_id)
                db.commit()
    except (*TEMPORARY, mastery.PredictionUnavailable) as error:
        raise self.retry(exc=error, countdown=30 * 4**self.request.retries) from error


@celery_app.task
def practice_training(run_id: str) -> None:
    with Session(get_engine(), expire_on_commit=False) as db:
        training.practise(db, uuid.UUID(run_id))


@celery_app.task(bind=True, max_retries=2)
def run_agents(self, user_id: str, run_id: str) -> None:  # type: ignore[no-untyped-def]
    """If the worker dies, another one gets the job and goes on after the last saved step."""
    try:
        runs.work(uuid.UUID(user_id), uuid.UUID(run_id))
        return
    except TEMPORARY as error:
        if self.request.retries < self.max_retries:
            raise self.retry(exc=error, countdown=30) from error
    except Exception:
        counters.add("jobs_failed")
        log.exception("The agents failed, run=%s", run_id)
    with _own_session(user_id) as db:
        run = runs.get(db, uuid.UUID(user_id), uuid.UUID(run_id), lock=True)
        runs.set_status(run, RunStatus.failed, "Something went wrong on our side. Try again.")
        db.commit()


@celery_app.task
def end_stuck_files() -> None:
    with Session(get_engine()) as db:
        for user_id in plans.everyone(db):
            act_as(db, user_id)
            materials.end_stuck(db, user_id)
            db.commit()


@celery_app.task
def watch() -> None:
    operations.watch()


@celery_app.task
def check_payments() -> None:
    with Session(get_engine()) as db:
        payments.check_open(db)


@celery_app.task(bind=True, max_retries=4)
def send_link(self, email: str, purpose: str) -> None:  # type: ignore[no-untyped-def]
    """The link is made here, so it is never in the queue."""
    with Session(get_engine(), expire_on_commit=False) as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is None or user.closed_at or demo.is_invented(user.email):
            return
        try:
            email_links.send(db, user, LinkPurpose(purpose))
        except OSError as error:
            log.warning("An email could not be sent: %s", type(error).__name__)
            raise self.retry(exc=error, countdown=30 * 4**self.request.retries) from error


@celery_app.task
def check_all_plans() -> None:
    """Every hour, because the students' days start at different times."""
    with Session(get_engine()) as db:
        students = plans.everyone(db)
    for user_id in students:
        check_plans.delay(str(user_id))
    check_training.delay()


@celery_app.task(bind=True, max_retries=2)
def check_plans(self, user_id: str) -> None:  # type: ignore[no-untyped-def]
    try:
        with _own_session(user_id) as db:
            plans.daily_check(db, uuid.UUID(user_id))
            db.commit()
    except TEMPORARY as error:
        raise self.retry(exc=error, countdown=60) from error


@celery_app.task(bind=True, max_retries=8)
def delete_student_files(self, user_id: str) -> None:  # type: ignore[no-untyped-def]
    try:
        storage.delete_student(uuid.UUID(user_id))
    except TEMPORARY as error:
        wait = min(3600, 30 * 4**self.request.retries)
        raise self.retry(exc=error, countdown=wait) from error


@celery_app.task(bind=True, max_retries=5)
def delete_files(self, prefix: str) -> None:  # type: ignore[no-untyped-def]
    try:
        storage.delete_prefix(prefix)
    except TEMPORARY as error:
        raise self.retry(exc=error, countdown=30 * 4**self.request.retries) from error
