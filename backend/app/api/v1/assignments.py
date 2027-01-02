import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, File, UploadFile
from pydantic import Field, StringConstraints, model_validator

from app.api.deps import CurrentUser, Db
from app.api.v1.materials import file_link
from app.api.v1.schemas import Input, Output, PassageRef, Patch
from app.db.models import Assignment, AssignmentPart, AssignmentTemplate, DraftStage
from app.errors import AppError
from app.services import academics, access, assignment_templates, assignments, materials
from app.services.assignment_file import KEYS, LASTING, MAX_BYTES, QUESTIONS

router = APIRouter(tags=["assignments"])


def _text(most: int, least: int = 0):  # type: ignore[no-untyped-def]
    return StringConstraints(strip_whitespace=True, min_length=least, max_length=most)


Short = Annotated[str, _text(120)]
WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


class SlotOut(Output):
    key: str
    value: str


class CoverLine(Output):
    id: str
    text: str
    slots: list[SlotOut]


class CoverBlock(Output):
    index: int
    text: str


class TemplateOut(Output):
    id: uuid.UUID
    name: str
    in_use: bool
    details: dict[str, str]
    sections: list[str]
    with_questions: bool
    with_references: bool


class TemplateDetail(TemplateOut):
    """`lines` are the words on the cover, with the facts that were found in them."""

    lines: list[CoverLine]
    choices: dict[str, str]
    start: int
    blocks: list[CoverBlock]


class StarterIn(Input):
    kind: Literal["assignment", "lab_report"]


class TemplatePatch(Patch):
    _required = (
        "name",
        "details",
        "choices",
        "start",
        "sections",
        "with_questions",
        "with_references",
        "use",
    )
    name: Annotated[str, _text(120, 1)] | None = None
    details: dict[str, Annotated[str, _text(200)]] | None = None
    choices: dict[str, str] | None = None
    start: Annotated[int, Field(ge=0, le=10_000)] | None = None
    sections: Annotated[list[Annotated[str, _text(80, 1)]], Field(max_length=12)] | None = None
    with_questions: bool | None = None
    with_references: bool | None = None
    use: bool | None = None

    @model_validator(mode="after")
    def _known(self) -> "TemplatePatch":
        if self.details is not None and not set(self.details) <= set(LASTING):
            raise ValueError("Unknown detail")
        allowed = {*KEYS, "keep", "remove"}
        if self.choices is not None and (
            len(self.choices) > 500
            or any(len(k) > 10 or v not in allowed for k, v in self.choices.items())
        ):
            raise ValueError("Unknown choice")
        if self.sections is not None and self.sections.count(QUESTIONS) != 1:
            raise ValueError("The questions need one place")
        return self


class AssignmentIn(Input):
    """The questions come as text in `brief`, or from a document of the course."""

    title: Annotated[str, _text(200)] = ""
    number: Annotated[str, _text(20)] = ""
    teacher: Short = ""
    due_on: date | None = None
    brief: Annotated[str, _text(assignments.LONGEST_BRIEF)] = ""
    material_id: uuid.UUID | None = None
    template_id: uuid.UUID | None = None
    wish: Annotated[str, _text(500)] = ""


class AssignmentPatch(Patch):
    _required = ("title", "number", "teacher", "handed_in")
    title: Annotated[str, _text(200, 1)] | None = None
    number: Annotated[str, _text(20)] | None = None
    teacher: Short | None = None
    due_on: date | None = None
    template_id: uuid.UUID | None = None
    handed_in: bool | None = None


class AssignmentOut(Output):
    id: uuid.UUID
    course_id: uuid.UUID
    title: str
    number: str
    due_on: date | None
    stage: DraftStage
    handed_in_at: datetime | None
    created_at: datetime


class OpenAssignment(AssignmentOut):
    course: str


class VivaOut(Output):
    question: str
    answer: str


class PartOut(Output):
    id: uuid.UUID
    heading: str
    question: str
    marks: float | None
    text: str
    drafted: bool
    can_undo: bool
    viva: list[VivaOut]


class NumberedSource(PassageRef):
    number: int


class CheckOut(Output):
    kind: Literal["cover", "empty", "add", "unchanged", "no_source", "source_gone"]
    text: str
    part_id: uuid.UUID | None


class AssignmentDetail(AssignmentOut):
    teacher: str
    brief: str
    note: str | None
    template_id: uuid.UUID
    template: str
    parts: list[PartOut]
    sources: list[NumberedSource]
    checks: list[CheckOut]


class PartPatch(Input):
    text: Annotated[str, Field(max_length=60_000)]


class AgainIn(Input):
    wish: Annotated[str, _text(300, 1)]


class FileOut(Output):
    """`url` is empty while the PDF is being made. Ask again after a second."""

    url: str | None


class NewAssignmentOut(Output):
    """What the form for a new assignment can fill in by itself."""

    number: str
    teacher: str


# --- Templates ---------------------------------------------------------------------------


def _template_out(row: AssignmentTemplate, in_use: bool) -> TemplateOut:
    return TemplateOut(
        id=row.id,
        name=row.name,
        in_use=in_use,
        details=row.details,
        sections=row.sections,
        with_questions=row.with_questions,
        with_references=row.with_references,
    )


def _template_detail(db: Db, row: AssignmentTemplate) -> TemplateDetail:
    found = assignment_templates.read(row)
    first = assignment_templates.list_all(db, row.user_id)[0]
    return TemplateDetail(
        **_template_out(row, first.id == row.id).model_dump(),
        lines=[
            CoverLine(
                id=line.id,
                text=line.text.strip(),
                slots=[SlotOut(key=s.key, value="" if s.token else s.value) for s in line.slots],
            )
            for line in found.lines
            if line.text.strip() or line.slots
        ],
        choices=row.choices,
        start=row.start,
        blocks=[CoverBlock(index=i, text=words) for i, words in found.blocks],
    )


@router.get("/assignment-templates")
def list_templates(user: CurrentUser, db: Db) -> list[TemplateOut]:
    """The one that new assignments get comes first."""
    rows = assignment_templates.list_all(db, user.id)
    return [_template_out(row, i == 0) for i, row in enumerate(rows)]


@router.post("/assignment-templates", status_code=201)
def add_template(user: CurrentUser, db: Db, file: Annotated[UploadFile, File()]) -> TemplateDetail:
    """A Word file: an empty template, or an assignment that was handed in before."""
    access.require(db, user.id)
    name = (file.filename or "template.docx").replace("\\", "/").rsplit("/", 1)[-1][-200:]
    if (file.size or 0) > MAX_BYTES:
        raise AppError(
            413, "too_large", f"A template can be {MAX_BYTES // 1024 // 1024} MB at most"
        )
    return _template_detail(db, assignment_templates.add(db, user, name, file.file.read()))


@router.post("/assignment-templates/starter", status_code=201)
def add_starter(body: StarterIn, user: CurrentUser, db: Db) -> TemplateDetail:
    access.require(db, user.id)
    return _template_detail(db, assignment_templates.add_starter(db, user, body.kind))


@router.get("/assignment-templates/{template_id}")
def read_template(template_id: uuid.UUID, user: CurrentUser, db: Db) -> TemplateDetail:
    return _template_detail(db, assignment_templates.get(db, user.id, template_id))


@router.patch("/assignment-templates/{template_id}")
def change_template(
    template_id: uuid.UUID, body: TemplatePatch, user: CurrentUser, db: Db
) -> TemplateDetail:
    row = assignment_templates.get(db, user.id, template_id)
    assignment_templates.change(db, row, body.model_dump(exclude_unset=True))
    return _template_detail(db, row)


@router.delete("/assignment-templates/{template_id}", status_code=204)
def delete_template(template_id: uuid.UUID, user: CurrentUser, db: Db) -> None:
    """Assignments that used it stay, and get the template in use."""
    assignment_templates.remove(db, assignment_templates.get(db, user.id, template_id))


@router.post("/assignment-templates/{template_id}/sample")
def sample_file(
    template_id: uuid.UUID, user: CurrentUser, db: Db, format: Literal["docx", "pdf"] = "pdf"
) -> FileOut:
    row = assignment_templates.get(db, user.id, template_id)
    return _file(*assignments.sample(db, row, user), format)


def _file(key: str, name: str, format: str) -> FileOut:
    if format == "docx":
        return FileOut(url=file_link(key, WORD, f"{name}.docx"))
    pdf = assignments.as_pdf(key)
    return FileOut(url=file_link(pdf, "application/pdf", f"{name}.pdf") if pdf else None)


# --- Assignments -------------------------------------------------------------------------


def _part_out(row: AssignmentPart) -> PartOut:
    return PartOut(
        id=row.id,
        heading=row.heading,
        question=row.question,
        marks=row.marks,
        text=row.text,
        drafted=row.drafted is not None,
        can_undo=row.before is not None,
        viva=[VivaOut(**v) for v in row.viva],
    )


def _detail(db: Db, user: CurrentUser, row: Assignment) -> AssignmentDetail:
    template = assignments.template_of(db, row)
    ready = row.stage == DraftStage.ready
    return AssignmentDetail(
        **AssignmentOut.model_validate(row).model_dump(),
        teacher=row.teacher,
        brief=row.brief,
        note=row.note,
        template_id=template.id,
        template=template.name,
        parts=[_part_out(p) for p in assignments.parts(db, row)],
        sources=[
            NumberedSource(
                number=s.number,
                material_id=s.material_id,
                material_name=name,
                page_no=s.page_no,
                page_label=s.page_label,
                quote=s.quote,
            )
            for s, name in assignments.sources(db, row)
        ],
        checks=[CheckOut.model_validate(c) for c in assignments.checks(db, row, user)]
        if ready
        else [],
    )


@router.get("/me/assignments")
def read_open(user: CurrentUser, db: Db) -> list[OpenAssignment]:
    """Assignments of every course that are not handed in yet."""
    return [
        OpenAssignment(**AssignmentOut.model_validate(row).model_dump(), course=course)
        for row, course in assignments.still_open(db, user.id)
    ]


@router.get("/courses/{course_id}/assignments", response_model=list[AssignmentOut])
def list_assignments(course_id: uuid.UUID, user: CurrentUser, db: Db) -> object:
    academics.get_course(db, user.id, course_id)
    return assignments.list_all(db, user.id, course_id)


@router.get("/courses/{course_id}/assignments/next")
def next_assignment(course_id: uuid.UUID, user: CurrentUser, db: Db) -> NewAssignmentOut:
    academics.get_course(db, user.id, course_id)
    numbers = [
        int(a.number) for a in assignments.list_all(db, user.id, course_id) if a.number.isdigit()
    ]
    return NewAssignmentOut(
        number=str(max(numbers, default=0) + 1),
        teacher=assignments.last_teacher(db, user.id, course_id),
    )


@router.post("/courses/{course_id}/assignments", status_code=201, response_model=AssignmentOut)
def create_assignment(
    course_id: uuid.UUID, body: AssignmentIn, user: CurrentUser, db: Db
) -> Assignment:
    course = academics.get_course(db, user.id, course_id)
    if not body.brief and not body.material_id:
        message = "Paste the questions, or choose the document that holds them"
        raise AppError(422, "invalid_input", message, {"brief": message})
    return assignments.create(db, user, course, body.model_dump())


@router.get("/assignments/{assignment_id}")
def read_assignment(assignment_id: uuid.UUID, user: CurrentUser, db: Db) -> AssignmentDetail:
    return _detail(db, user, assignments.get(db, user.id, assignment_id))


@router.patch("/assignments/{assignment_id}")
def change_assignment(
    assignment_id: uuid.UUID, body: AssignmentPatch, user: CurrentUser, db: Db
) -> AssignmentDetail:
    row = assignments.get(db, user.id, assignment_id, lock=True)
    values = body.model_dump(exclude_unset=True)
    if values.get("template_id"):
        assignment_templates.get(db, user.id, values["template_id"])
    if "handed_in" in values:
        assignments.hand_in(row, values.pop("handed_in"))
    for name, value in values.items():
        setattr(row, name, value)
    db.flush()
    return _detail(db, user, row)


@router.delete("/assignments/{assignment_id}", status_code=204)
def delete_assignment(assignment_id: uuid.UUID, user: CurrentUser, db: Db) -> None:
    row = assignments.get(db, user.id, assignment_id, lock=True)
    db.delete(row)
    materials.clean_files(db, user.id, [row.prefix])


@router.post("/assignments/{assignment_id}/retry", status_code=202)
def retry_assignment(assignment_id: uuid.UUID, user: CurrentUser, db: Db) -> AssignmentDetail:
    row = assignments.get(db, user.id, assignment_id, lock=True)
    assignments.retry(db, row)
    return _detail(db, user, row)


@router.post("/assignments/{assignment_id}/file")
def assignment_file(
    assignment_id: uuid.UUID, user: CurrentUser, db: Db, format: Literal["docx", "pdf"] = "docx"
) -> FileOut:
    """The finished assignment in the student's template."""
    row = assignments.get(db, user.id, assignment_id)
    return _file(*assignments.make_file(db, row, user), format)


@router.patch("/assignment-parts/{part_id}")
def save_part(part_id: uuid.UUID, body: PartPatch, user: CurrentUser, db: Db) -> AssignmentDetail:
    part = assignments.get_part(db, user.id, part_id)
    part.text = body.text
    db.flush()
    return _detail(db, user, assignments.get(db, user.id, part.assignment_id))


@router.post("/assignment-parts/{part_id}/again")
def write_part_again(
    part_id: uuid.UUID, body: AgainIn, user: CurrentUser, db: Db
) -> AssignmentDetail:
    """The AI changes one answer as the student wishes."""
    part = assignments.get_part(db, user.id, part_id)
    assignments.write_again(db, part, body.wish)
    return _detail(db, user, assignments.get(db, user.id, part.assignment_id))


@router.post("/assignment-parts/{part_id}/undo")
def undo_part(part_id: uuid.UUID, user: CurrentUser, db: Db) -> AssignmentDetail:
    part = assignments.get_part(db, user.id, part_id)
    assignments.undo(db, part)
    return _detail(db, user, assignments.get(db, user.id, part.assignment_id))
