import enum
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated
from zoneinfo import available_timezones

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    PlainSerializer,
    StringConstraints,
    model_validator,
)

from app.db.models import Category, ExamFormat, LinkStatus, ReadMethod, Role, Status

_ZONES = available_timezones()


def _known_zone(value: str) -> str:
    if value not in _ZONES:
        raise ValueError("Unknown time zone")
    return value


def _name(max_length: int):  # type: ignore[no-untyped-def]
    return StringConstraints(strip_whitespace=True, min_length=1, max_length=max_length)


TimeZone = Annotated[str, AfterValidator(_known_zone)]
Grade = Annotated[Decimal, Field(ge=1, le=100, max_digits=5, decimal_places=2)]
GradeOut = Annotated[Decimal, PlainSerializer(float, return_type=float)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Patch(Input):
    """A partial update. Fields listed in `_required` may be left out but not set to null."""

    _required: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _no_nulls(self):  # type: ignore[no-untyped-def]
        for name in self._required:
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be empty")
        return self


class Output(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class RegisterIn(Input):
    email: EmailStr
    password: Annotated[str, Field(min_length=10, max_length=128)]
    full_name: Annotated[str, _name(120)]
    time_zone: TimeZone = "UTC"


class LoginIn(Input):
    email: EmailStr
    password: Annotated[str, Field(min_length=1, max_length=128)]


class TokenOut(Output):
    access_token: str
    token_type: str = "bearer"  # noqa: S105


class UserOut(Output):
    id: uuid.UUID
    email: str
    full_name: str
    institution: str | None
    programme: str | None
    daily_minutes: int
    time_zone: str
    role: Role


class UserPatch(Patch):
    _required = ("full_name", "daily_minutes", "time_zone")
    full_name: Annotated[str, _name(120)] | None = None
    institution: Annotated[str, _name(160)] | None = None
    programme: Annotated[str, _name(160)] | None = None
    daily_minutes: Annotated[int, Field(ge=15, le=960)] | None = None
    time_zone: TimeZone | None = None


class SemesterIn(Input):
    name: Annotated[str, _name(80)]
    starts_on: date
    ends_on: date


class SemesterPatch(Patch):
    _required = ("name", "starts_on", "ends_on")
    name: Annotated[str, _name(80)] | None = None
    starts_on: date | None = None
    ends_on: date | None = None


class SemesterOut(Output):
    id: uuid.UUID
    name: str
    starts_on: date
    ends_on: date


class SemesterPage(Output):
    items: list[SemesterOut]
    total: int


class CourseIn(Input):
    semester_id: uuid.UUID
    title: Annotated[str, _name(160)]
    code: Annotated[str, _name(30)] | None = None
    exam_at: AwareDatetime | None = None
    exam_format: ExamFormat | None = None
    target_grade: Grade | None = None


class CoursePatch(Patch):
    _required = ("semester_id", "title")
    semester_id: uuid.UUID | None = None
    title: Annotated[str, _name(160)] | None = None
    code: Annotated[str, _name(30)] | None = None
    exam_at: AwareDatetime | None = None
    exam_format: ExamFormat | None = None
    target_grade: Grade | None = None


class CourseOut(Output):
    id: uuid.UUID
    semester_id: uuid.UUID
    title: str
    code: str | None
    exam_at: datetime | None
    exam_format: ExamFormat | None
    target_grade: GradeOut | None


class CoursePage(Output):
    items: list[CourseOut]
    total: int


class ConsentsBody(Input):
    handwriting_llm: bool
    model_training: bool
    course_llm: bool


class ConsentsOut(ConsentsBody):
    # False when this server has no LLM key, so these permissions have no effect yet.
    ai_available: bool


class MaterialOut(Output):
    id: uuid.UUID
    name: str
    folder: str
    category: Category
    kind: str | None
    size: int
    status: Status
    error: str | None
    page_count: int
    duplicate_of: uuid.UUID | None
    pages_to_review: int = 0
    review_pages: list[int] = []


class ArchiveOut(Output):
    id: uuid.UUID
    name: str
    status: Status
    error: str | None


class MaterialPage(Output):
    items: list[MaterialOut]
    total: int
    # ZIP files of the last day that are waiting or could not be unpacked.
    archives: list[ArchiveOut]


class MaterialPatch(Input):
    category: Category


class BatchOut(Output):
    id: uuid.UUID
    name: str
    status: Status
    error: str | None
    files: list[MaterialOut]


class PageOut(Output):
    page_no: int
    label: str
    text: str
    method: ReadMethod
    confidence: float | None
    unsure: list[str]
    needs_review: bool
    note: str | None
    figures: int
    has_image: bool
    image_url: str | None = None


class PagePatch(Input):
    """Leave out `text` to confirm the page as it is."""

    text: Annotated[str, Field(max_length=50_000)] | None = None


class LinkOut(Output):
    url: str


class SearchHit(Output):
    chunk_id: uuid.UUID
    material_id: uuid.UUID
    material_name: str
    page_no: int
    page_label: str
    needs_review: bool
    heading: str | None
    text: str


class SearchOut(Output):
    items: list[SearchHit]


class PassageRef(Output):
    material_id: uuid.UUID
    material_name: str
    page_no: int
    page_label: str
    quote: str


class SourceOut(PassageRef):
    concept: str


class ConflictOut(Output):
    id: uuid.UUID
    explanation: str
    first: PassageRef
    second: PassageRef


class Coverage(enum.StrEnum):
    covered = "covered"
    thin = "thin"
    missing = "missing"
    in_parts = "in_parts"


class TopicOut(Output):
    id: uuid.UUID
    name: str
    parent_id: uuid.UUID | None
    in_syllabus: bool
    exam_weight: float | None
    edited: bool
    coverage: Coverage
    sources: list[SourceOut]
    conflicts: list[ConflictOut]


class LinkRow(Output):
    id: uuid.UUID
    from_topic: uuid.UUID
    to_topic: uuid.UUID
    status: LinkStatus
    reason: str


class MapStatus(Output):
    status: Status | None
    error: str | None
    built_at: datetime | None


class MapOut(MapStatus):
    from_syllabus: bool
    # True when documents were added or corrected after the last build.
    outdated: bool
    topics: list[TopicOut]
    links: list[LinkRow]


TopicName = Annotated[str, Field(min_length=2, max_length=200)]
Weight = Annotated[float, Field(ge=0, le=100)]


class TopicIn(Input):
    name: TopicName
    exam_weight: Weight | None = None


class TopicPatch(Input):
    name: TopicName | None = None
    exam_weight: Weight | None = None


class LinkPatch(Input):
    agrees: bool
