"""Assignments: from the teacher's sheet to a file in the student's own template."""

import hashlib
import json
import logging
import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import (
    Assignment,
    AssignmentPart,
    AssignmentSource,
    AssignmentTemplate,
    Category,
    Course,
    DraftStage,
    Material,
    Page,
    Status,
    User,
)
from app.db.session import act_as
from app.errors import AppError, NotFound
from app.ingestion.filetypes import BadFile
from app.platform import llm, storage
from app.platform.store import get_redis
from app.services import (
    assignment_file,
    assignment_templates,
    consents,
    drafts,
    materials,
    plans,
)
from app.services.assignment_file import Content, Part, pieces
from app.services.drafts import CODE, MARK, OPEN

log = logging.getLogger("examready")
STUCK_AFTER = timedelta(minutes=15)
LONGEST_BRIEF = 20_000


# --- Rows --------------------------------------------------------------------------------


def get(
    db: Session, user_id: uuid.UUID, assignment_id: uuid.UUID, lock: bool = False
) -> Assignment:
    query = select(Assignment).where(Assignment.id == assignment_id, Assignment.user_id == user_id)
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise NotFound("Assignment")
    return row


def list_all(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> Sequence[Assignment]:
    return db.scalars(
        select(Assignment)
        .where(Assignment.user_id == user_id, Assignment.course_id == course_id)
        .order_by(Assignment.created_at.desc())
    ).all()


def still_open(db: Session, user_id: uuid.UUID) -> Sequence[tuple[Assignment, str]]:
    """What is not handed in yet, in every course. The nearest date comes first."""
    rows = db.execute(
        select(Assignment, Course.title)
        .join(Course, Course.id == Assignment.course_id)
        .where(Assignment.user_id == user_id, Assignment.handed_in_at.is_(None))
        .order_by(Assignment.due_on.asc().nulls_last(), Assignment.created_at)
        .limit(20)
    )
    return [(row[0], row[1]) for row in rows]


def parts(db: Session, assignment: Assignment) -> Sequence[AssignmentPart]:
    return db.scalars(
        select(AssignmentPart)
        .where(
            AssignmentPart.assignment_id == assignment.id,
            AssignmentPart.user_id == assignment.user_id,
        )
        .order_by(AssignmentPart.position)
    ).all()


def get_part(db: Session, user_id: uuid.UUID, part_id: uuid.UUID) -> AssignmentPart:
    row = db.scalar(
        select(AssignmentPart).where(
            AssignmentPart.id == part_id, AssignmentPart.user_id == user_id
        )
    )
    if row is None:
        raise NotFound("Answer")
    return row


def sources(db: Session, assignment: Assignment) -> list[tuple[AssignmentSource, str]]:
    rows = db.execute(
        select(AssignmentSource, Material.name)
        .join(Material, Material.id == AssignmentSource.material_id)
        .where(
            AssignmentSource.assignment_id == assignment.id,
            AssignmentSource.user_id == assignment.user_id,
        )
        .order_by(AssignmentSource.number)
    )
    return [(row[0], row[1]) for row in rows]


# --- Starting ----------------------------------------------------------------------------


def create(db: Session, user: User, course: Course, values: dict[str, object]) -> Assignment:
    """Save the sheet and let a worker write the first draft."""
    consents.require_ai(db, user.id)
    row = Assignment(
        user_id=user.id, course_id=course.id, stage=DraftStage.preparing, stage_at=datetime.now(UTC)
    )
    for name, value in values.items():
        setattr(row, name, value)
    if row.material_id:
        row.brief = _sheet(db, user.id, course.id, row.material_id)
    if not row.teacher:  # usually the same person for the whole course
        row.teacher = last_teacher(db, user.id, course.id)
    if not row.number:
        row.number = number_on(row.brief) or next_number(db, user.id, course.id)
    if row.template_id:
        assignment_templates.get(db, user.id, row.template_id)
    else:
        row.template_id = assignment_templates.in_use(db, user).id
    db.add(row)
    db.flush()
    _queue(db, row)
    return row


def number_on(sheet: str) -> str:
    """The number in the heading of a sheet, such as "Assignment # 2"."""
    found = re.search(
        r"\b(?:assignment|homework|lab(?:[ \t]+(?:report|task))?)[ \t]*"
        r"(?:no\b\.?|number|#|-)?[ \t:]*"
        r"0*([1-9]\d?)\b(?![ \t]*(?:%|marks?\b|points?\b|[./-]\d))",
        re.sub(r"(?m):[ \t]*(?=\d+[.)][ \t])", ":\n", sheet[:600]),
        re.I,
    )
    return found.group(1) if found else ""


def next_number(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> str:
    numbers = [int(a.number) for a in list_all(db, user_id, course_id) if a.number.isdigit()]
    return str(max(numbers, default=0) + 1)


def _sheet(db: Session, user_id: uuid.UUID, course_id: uuid.UUID, material_id: uuid.UUID) -> str:
    material = materials.get(db, user_id, material_id)
    if material.course_id != course_id:
        raise NotFound("Document")
    if material.status != Status.ready:
        raise AppError(409, "not_ready", "This document is not read yet. Try again in a moment.")
    texts = db.scalars(
        select(Page.text)
        .where(Page.material_id == material_id, Page.user_id == user_id)
        .order_by(Page.page_no)
    )
    text = "\n\n".join(t for t in texts if t.strip())
    if not text:
        message = "No text was found in this document. Type the questions instead."
        raise AppError(422, "no_text", message, {"material_id": message})
    if len(text) > LONGEST_BRIEF:
        message = "This document is too long for an assignment sheet. Paste only the questions."
        raise AppError(422, "too_long", message, {"material_id": message})
    # So that it is listed as an assignment, and the topic map does not take it for a lecture.
    if material.category == Category.other:
        material.category = Category.assignment
    return text


def _queue(db: Session, row: Assignment) -> None:
    from app.workers import tasks

    user_id, assignment_id = row.user_id, row.id
    db.commit()
    act_as(db, user_id)
    try:
        tasks.draft_assignment.delay(str(user_id), str(assignment_id))
    except tasks.QUEUE_ERRORS:
        log.exception("The job queue is not reachable")
        set_stage(row, DraftStage.failed, "The draft could not be started. Try again.")
    db.flush()
    db.refresh(row)


def set_stage(row: Assignment, stage: DraftStage, note: str | None = None) -> None:
    row.stage, row.note, row.stage_at = stage, note, datetime.now(UTC)


def retry(db: Session, row: Assignment) -> None:
    """Goes on where it stopped, so answers that are there cost nothing again."""
    stuck = row.stage == DraftStage.preparing and row.stage_at < datetime.now(UTC) - STUCK_AFTER
    if row.stage != DraftStage.failed and not stuck:
        raise AppError(409, "not_failed", "This draft does not need to be started again")
    consents.require_ai(db, row.user_id)
    set_stage(row, DraftStage.preparing)
    _queue(db, row)


def prepare(db: Session, user_id: uuid.UUID, assignment_id: uuid.UUID) -> None:
    """The job of the worker. What is finished is saved after each step."""
    row = db.scalar(select(Assignment).where(Assignment.id == assignment_id))
    if row is None or row.stage != DraftStage.preparing:
        return
    if not parts(db, row):
        brief = row.brief
        db.commit()
        title, found = drafts.split(user_id, brief)
        act_as(db, user_id)
        row = db.scalar(select(Assignment).where(Assignment.id == assignment_id).with_for_update())
        if row is None:
            return
        row.title = row.title or title or "Assignment"
        if not parts(db, row):
            template = template_of(db, row)
            for part in drafts.with_sections(found, template):
                part.id, part.user_id, part.assignment_id = uuid.uuid4(), user_id, row.id
                db.add(part)
        db.commit()
        act_as(db, user_id)
    for _ in range(2):  # a part that was left out gets a second chance
        open_parts = [p for p in parts(db, row) if p.drafted is None]
        for i in range(0, len(open_parts), drafts.AT_ONCE):
            drafts.write(db, row, open_parts[i : i + drafts.AT_ONCE])
    row = db.scalar(
        select(Assignment)
        .where(Assignment.id == assignment_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None:
        return
    missing = [p.heading for p in parts(db, row) if p.drafted is None]
    note = f"No draft was written for {', '.join(missing)}."[:300] if missing else None
    set_stage(row, DraftStage.ready, note)


def template_of(db: Session, row: Assignment) -> AssignmentTemplate:
    """The template it was made with. If that one was deleted, the one in use."""
    if row.template_id:
        return assignment_templates.get(db, row.user_id, row.template_id)
    return assignment_templates.in_use(db, db.get_one(User, row.user_id))


# --- The student's work ------------------------------------------------------------------


def write_again(db: Session, part: AssignmentPart, wish: str) -> None:
    consents.require_ai(db, part.user_id)
    row = get(db, part.user_id, part.assignment_id)
    if row.stage == DraftStage.preparing:
        raise AppError(409, "not_ready", "The first draft is still being written")
    try:
        drafts.write_again(db, row, part, wish)
    except llm.DailyLimitReached:
        message = "Today's AI limit is used up. Try again tomorrow."
        raise AppError(429, "daily_limit", message) from None
    except llm.LlmUnavailable:
        message = "The AI service is busy or its free limit is used up. Try again later."
        raise AppError(503, "ai_busy", message) from None


def undo(db: Session, part: AssignmentPart) -> None:
    if part.before is None:
        raise AppError(409, "nothing_before", "There is no earlier text")
    part.text, part.before = part.before, None
    db.flush()


@dataclass
class Check:
    kind: str  # cover, empty, add, unchanged, no_source or source_gone
    text: str
    part_id: uuid.UUID | None = None


_NAMES = {
    "reg_no": "registration number",
    "course_code": "course code",
    "number": "assignment number",
}


def _prose(text: str) -> str:
    """The text without code, where brackets mean something else."""
    return "".join(CODE.split(text)[::2])


def checks(db: Session, row: Assignment, user: User) -> list[Check]:
    """What is left to do before it can be handed in. Nothing here stops the student."""
    found: list[Check] = []
    template = template_of(db, row)
    empty = assignment_templates.empty_details(template, values(db, row, template, user))
    if empty:
        names = ", ".join(_NAMES.get(k, k) for k in empty)
        found.append(Check("cover", f"Empty on the cover: {names}"))
    known = {source.number for source, _ in sources(db, row)}
    for part in parts(db, row):
        text = part.text
        if not text.strip():
            found.append(Check("empty", "Nothing is written yet", part.id))
            continue
        if count := len(OPEN.findall(text)):
            what = "1 thing" if count == 1 else f"{count} things"
            found.append(Check("add", f"{what} for you to add", part.id))
        if text == part.drafted:
            message = "Still the AI's words"
            found.append(Check("unchanged", message, part.id))
        if gone := {int(n) for n in MARK.findall(_prose(text))} - known:
            names = ", ".join(f"[{n}]" for n in sorted(gone))
            found.append(Check("source_gone", f"The document behind {names} is gone", part.id))
        bare = [
            p
            for p in pieces(text)
            if p.kind == "text" and not MARK.search(p.text) and not OPEN.fullmatch(p.text)
        ]
        if part.question and bare:
            what = "1 paragraph is" if len(bare) == 1 else f"{len(bare)} paragraphs are"
            message = f"{what} not from your documents"
            found.append(Check("no_source", message, part.id))
        elif part.question and OPEN.sub("", text).strip() and not MARK.search(_prose(text)):
            found.append(Check("no_source", "Nothing here is from your documents", part.id))
    return found


# --- The file ----------------------------------------------------------------------------


def values(
    db: Session, row: Assignment, template: AssignmentTemplate, user: User
) -> dict[str, str]:
    """Every fact that a cover can ask for."""
    course = db.get_one(Course, row.course_id)
    day = row.due_on or plans.local(user)
    return {
        **template.details,
        "course": course.title,
        "course_code": course.code or "",
        "teacher": row.teacher,
        "title": row.title,
        "number": row.number,
        "date": f"{day.day} {day:%B %Y}",
    }


def _numbered(
    texts: Sequence[str], found: Sequence[tuple[AssignmentSource, str]]
) -> tuple[list[str], list[str]]:
    """Give the pages numbers in the order of the text, and list them as references."""
    pages = {s.number: (s.material_id, s.page_no) for s, _ in found}
    names = {(s.material_id, s.page_no): f"{name}, {s.page_label}" for s, name in found}
    given: dict[tuple[uuid.UUID, int], int] = {}

    def change(text: str) -> str:
        def one(match: re.Match[str]) -> str:
            page = pages.get(int(match.group(1)))
            if page is None:
                return match.group()
            return f"[{given.setdefault(page, len(given) + 1)}]"

        bits = [b if i % 2 else MARK.sub(one, b) for i, b in enumerate(CODE.split(text))]
        # Two quotes of one page have the same number now.
        return re.sub(r"(\[\d+\])(?: \1)+", r"\1", "".join(bits))

    changed = [change(text) for text in texts]
    return changed, [f"[{n}]\t{names[page]}" for page, n in given.items()]


def make_file(db: Session, row: Assignment, user: User) -> tuple[str, str]:
    """Write the Word file and store it. Returns its storage key and a name for the download."""
    if row.stage != DraftStage.ready:
        raise AppError(409, "not_ready", "The draft is not ready yet")
    template = template_of(db, row)
    written = parts(db, row)
    texts, references = _numbered([p.text for p in written], sources(db, row))
    facts = values(db, row, template, user)
    content = Content(
        title=row.title,
        author=facts["name"],
        parts=[Part(p.heading, p.question, text) for p, text in zip(written, texts, strict=True)],
        references=references if template.with_references else [],
    )
    return _store(row.prefix, template, facts, content), _file_name(row)


def sample(db: Session, template: AssignmentTemplate, user: User) -> tuple[str, str]:
    """The template with made-up answers, to see whether it was understood."""
    facts = {
        **template.details,
        "course": "Your course",
        "course_code": "ABC-123",
        "teacher": "Your teacher",
        "title": "The title of your assignment",
        "number": "1",
        "date": f"{plans.local(user).day} {plans.local(user):%B %Y}",
    }
    answer = (
        "Here stands your answer, with a number for each source [1].\n\n- A list\n- looks like this"
    )
    shown = []
    for name in template.sections:
        if name == assignment_file.QUESTIONS:
            shown.append(Part("Question 1", "Here stands the question of your teacher.", answer))
            shown.append(Part("Question 2", "Here stands the next question.", answer))
        else:
            shown.append(Part(name, "", "A short text of this section."))
    references = ["[1]\tLecture 1.pdf, Page 3"] if template.with_references else []
    content = Content("Sample", facts["name"], shown, references)
    name = f"{template.name} - sample"
    return _store(template.prefix + "samples/", template, facts, content), name


def _file_name(row: Assignment) -> str:
    number = f"Assignment {row.number} - " if row.number else ""
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", f"{number}{row.title}").strip()[:120]


def _store(
    prefix: str, template: AssignmentTemplate, facts: dict[str, str], content: Content
) -> str:
    """The name of the file comes from what is in it, so the same one is never made twice."""
    parts_of_it = [
        str(template.id),
        template.start,
        template.choices,
        template.with_questions,
        facts,
        content.title,
        [[p.heading, p.question, p.text] for p in content.parts],
        content.references,
    ]
    digest = hashlib.sha256(json.dumps(parts_of_it, sort_keys=True).encode()).hexdigest()[:32]
    key = f"{prefix}{digest}.docx"
    there = storage.list_keys(prefix)
    if key in there:
        return key
    try:
        data = assignment_file.build(
            assignment_templates.file(template),
            template.start,
            template.choices,
            facts,
            content,
            template.with_questions,
        )
    except BadFile as problem:
        raise AppError(422, "bad_file", str(problem)) from None
    for old in there:
        storage.delete_prefix(old)
    storage.put(key, data)
    return key


def as_pdf(key: str) -> str | None:
    """The PDF of a stored Word file, or None while a worker makes it."""
    from app.workers import tasks

    pdf = key.removesuffix("docx") + "pdf"
    if storage.list_keys(pdf):
        return pdf
    state = f"pdf:{hashlib.sha256(key.encode()).hexdigest()}"
    store = get_redis()
    if store.get(state) == b"failed":
        store.delete(state)
        raise AppError(503, "no_pdf", "The PDF could not be made. Download the Word file instead.")
    if store.set(state, "working", nx=True, ex=180):
        try:
            tasks.make_pdf.delay(key, pdf, state)
        except tasks.QUEUE_ERRORS:
            store.delete(state)
            raise AppError(503, "no_pdf", "The PDF could not be made. Try again later.") from None
        if storage.list_keys(pdf):  # jobs can run at once, as in the tests
            return pdf
    return None


def last_teacher(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> str:
    """Who set the last assignment of the course."""
    return (
        db.scalar(
            select(Assignment.teacher)
            .where(
                Assignment.user_id == user_id,
                Assignment.course_id == course_id,
                func.length(Assignment.teacher) > 0,
            )
            .order_by(Assignment.created_at.desc())
            .limit(1)
        )
        or ""
    )


def hand_in(row: Assignment, done: bool) -> None:
    row.handed_in_at = (row.handed_in_at or datetime.now(UTC)) if done else None
