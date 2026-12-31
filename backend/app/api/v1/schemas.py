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

from app.db.models import ExamFormat, Role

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
