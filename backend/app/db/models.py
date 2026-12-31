import enum
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    MetaData,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {datetime: DateTime(timezone=True)}


class Role(enum.StrEnum):
    student = "student"
    admin = "admin"


class ExamFormat(enum.StrEnum):
    written = "written"
    mcq = "mcq"
    mixed = "mixed"
    practical = "practical"
    oral = "oral"


def _text_enum(cls: type[enum.StrEnum], name: str) -> Enum:
    return Enum(cls, name=name, native_enum=False, length=20, create_constraint=True)


class Record:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class User(Record, Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("daily_minutes BETWEEN 15 AND 960", name="daily_minutes_range"),
        CheckConstraint("email = lower(email)", name="email_lowercase"),
    )

    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(120))
    institution: Mapped[str | None] = mapped_column(String(160))
    programme: Mapped[str | None] = mapped_column(String(160))
    daily_minutes: Mapped[int] = mapped_column(default=120)
    time_zone: Mapped[str] = mapped_column(String(64), default="UTC")
    role: Mapped[Role] = mapped_column(_text_enum(Role, "role"), default=Role.student)


class RefreshToken(Record, Base):
    """Each login starts a family. Using a token twice ends its whole family."""

    __tablename__ = "refresh_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    family_id: Mapped[uuid.UUID] = mapped_column(index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]


class Semester(Record, Base):
    __tablename__ = "semesters"
    __table_args__ = (
        CheckConstraint("ends_on > starts_on", name="dates_in_order"),
        # Lets a course reference (id, user_id), so it can never sit in another student's semester.
        UniqueConstraint("id", "user_id"),
        UniqueConstraint("user_id", "name"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(80))
    starts_on: Mapped[date]
    ends_on: Mapped[date]


class Course(Record, Base):
    __tablename__ = "courses"
    __table_args__ = (
        ForeignKeyConstraint(
            ["semester_id", "user_id"], ["semesters.id", "semesters.user_id"], ondelete="CASCADE"
        ),
        CheckConstraint("target_grade BETWEEN 1 AND 100", name="target_grade_range"),
        Index("ix_courses_user_exam", "user_id", "exam_at"),
        Index("ix_courses_semester_id", "semester_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    semester_id: Mapped[uuid.UUID]
    title: Mapped[str] = mapped_column(String(160))
    code: Mapped[str | None] = mapped_column(String(30))
    exam_at: Mapped[datetime | None]
    exam_format: Mapped[ExamFormat | None] = mapped_column(_text_enum(ExamFormat, "exam_format"))
    # A percentage. The planner divides it by 100.
    target_grade: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
