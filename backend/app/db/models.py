import enum
import uuid
from datetime import date, datetime
from decimal import Decimal

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CheckConstraint,
    Computed,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    MetaData,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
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


class Category(enum.StrEnum):
    lecture = "lecture"
    textbook = "textbook"
    handwritten = "handwritten"
    assignment = "assignment"
    lab_manual = "lab_manual"
    past_paper = "past_paper"
    syllabus = "syllabus"
    other = "other"


class Status(enum.StrEnum):
    queued = "queued"
    processing = "processing"
    ready = "ready"
    failed = "failed"  # worth trying again
    rejected = "rejected"  # the file itself is not acceptable
    duplicate = "duplicate"


class ReadMethod(enum.StrEnum):
    text = "text"
    ocr = "ocr"
    handwriting = "handwriting"
    corrected = "corrected"


class Purpose(enum.StrEnum):
    handwriting_llm = "handwriting_llm"
    model_training = "model_training"
    # Passages of the student's documents, for the topic map and later AI features.
    course_llm = "course_llm"


class LinkStatus(enum.StrEnum):
    inferred = "inferred"  # proposed by the LLM
    confirmed = "confirmed"  # written in the syllabus, or agreed by the student
    rejected = "rejected"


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
        UniqueConstraint("id", "user_id"),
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


class Consent(Record, Base):
    """One row per permission given. Withdrawing fills in the end date, so history is kept."""

    __tablename__ = "consents"
    __table_args__ = (
        Index(
            "uq_consents_active",
            "user_id",
            "purpose",
            unique=True,
            postgresql_where="withdrawn_at IS NULL",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    purpose: Mapped[Purpose] = mapped_column(_text_enum(Purpose, "purpose"))
    withdrawn_at: Mapped[datetime | None]


class UploadBatch(Record, Base):
    """The files sent in one upload. A ZIP keeps its key here until it is unpacked."""

    __tablename__ = "upload_batches"
    __table_args__ = (
        ForeignKeyConstraint(
            ["course_id", "user_id"], ["courses.id", "courses.user_id"], ondelete="CASCADE"
        ),
        UniqueConstraint("id", "user_id"),
        Index("ix_upload_batches_course_id", "course_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    course_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(String(255))
    category: Mapped[Category | None] = mapped_column(_text_enum(Category, "category"))
    zip_key: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[Status] = mapped_column(_text_enum(Status, "status"))
    error: Mapped[str | None] = mapped_column(String(300))


class Material(Record, Base):
    __tablename__ = "course_materials"
    __table_args__ = (
        ForeignKeyConstraint(
            ["course_id", "user_id"], ["courses.id", "courses.user_id"], ondelete="CASCADE"
        ),
        UniqueConstraint("id", "user_id"),
        Index("ix_course_materials_course_sha", "course_id", "sha256"),
        Index("ix_course_materials_batch_id", "batch_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    course_id: Mapped[uuid.UUID]
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("upload_batches.id", ondelete="SET NULL")
    )
    name: Mapped[str] = mapped_column(String(255))
    folder: Mapped[str] = mapped_column(String(500), default="")
    category: Mapped[Category] = mapped_column(_text_enum(Category, "category"))
    kind: Mapped[str | None] = mapped_column(String(10))
    size: Mapped[int]
    sha256: Mapped[str | None] = mapped_column(String(64))
    # Changes when the file is replaced, so a job for the old file cannot save its result.
    version: Mapped[uuid.UUID] = mapped_column(default=uuid.uuid4)
    status: Mapped[Status] = mapped_column(_text_enum(Status, "status"))
    status_at: Mapped[datetime] = mapped_column(server_default=func.now())
    error: Mapped[str | None] = mapped_column(String(300))
    duplicate_of: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("course_materials.id", ondelete="SET NULL")
    )
    page_count: Mapped[int] = mapped_column(default=0)

    @property
    def prefix(self) -> str:
        return f"{self.user_id}/{self.course_id}/{self.id}/{self.version}/"


class Page(Record, Base):
    __tablename__ = "document_pages"
    __table_args__ = (
        ForeignKeyConstraint(
            ["material_id", "user_id"],
            ["course_materials.id", "course_materials.user_id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("id", "user_id"),
        UniqueConstraint("material_id", "page_no"),
        CheckConstraint("confidence BETWEEN 0 AND 1", name="confidence_range"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    material_id: Mapped[uuid.UUID]
    page_no: Mapped[int]
    label: Mapped[str] = mapped_column(String(120))
    text: Mapped[str] = mapped_column(Text)
    method: Mapped[ReadMethod] = mapped_column(_text_enum(ReadMethod, "method"))
    confidence: Mapped[float | None]
    # Parts the reader was unsure about, shown to the student for checking.
    unsure: Mapped[list[str]] = mapped_column(JSONB, default=list)
    needs_review: Mapped[bool] = mapped_column(default=False)
    note: Mapped[str | None] = mapped_column(String(300))
    heading_before: Mapped[str | None] = mapped_column(String(300))
    figures: Mapped[int] = mapped_column(default=0)
    has_image: Mapped[bool] = mapped_column(default=False)


class Chunk(Record, Base):
    """A searchable passage. It belongs to exactly one page, so its citation is exact."""

    __tablename__ = "document_chunks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["page_id", "user_id"],
            ["document_pages.id", "document_pages.user_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["course_id", "user_id"], ["courses.id", "courses.user_id"], ondelete="CASCADE"
        ),
        UniqueConstraint("id", "user_id"),
        Index("ix_document_chunks_course_id", "course_id"),
        Index("ix_document_chunks_page_id", "page_id"),
        Index("ix_document_chunks_words", "words", postgresql_using="gin"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    course_id: Mapped[uuid.UUID]
    page_id: Mapped[uuid.UUID]
    position: Mapped[int]
    heading: Mapped[str | None] = mapped_column(String(300))
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(Vector(384))
    embedding_model: Mapped[str] = mapped_column(String(80))
    words: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', coalesce(heading, '') || ' ' || text)", persisted=True),
    )


def _owned(column: str, table: str) -> ForeignKeyConstraint:
    """A link to a parent row that must belong to the same student."""
    return ForeignKeyConstraint(
        [column, "user_id"], [f"{table}.id", f"{table}.user_id"], ondelete="CASCADE"
    )


class CourseMap(Record, Base):
    """The state of the topic map of one course."""

    __tablename__ = "course_maps"
    __table_args__ = (_owned("course_id", "courses"), UniqueConstraint("course_id"))

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    course_id: Mapped[uuid.UUID]
    status: Mapped[Status] = mapped_column(_text_enum(Status, "status"))
    status_at: Mapped[datetime] = mapped_column(server_default=func.now())
    error: Mapped[str | None] = mapped_column(String(300))
    built_at: Mapped[datetime | None]
    from_syllabus: Mapped[bool] = mapped_column(default=False)


class Topic(Record, Base):
    __tablename__ = "topics"
    __table_args__ = (
        _owned("course_id", "courses"),
        UniqueConstraint("id", "user_id"),
        Index("ix_topics_course_id", "course_id"),
        CheckConstraint("exam_weight BETWEEN 0 AND 100", name="weight_range"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    course_id: Mapped[uuid.UUID]
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("topics.id", ondelete="SET NULL")
    )
    name: Mapped[str] = mapped_column(String(200))
    # The first name in simple form. A new build uses it to recognise a renamed topic.
    found_as: Mapped[str] = mapped_column(String(200))
    position: Mapped[int]
    in_syllabus: Mapped[bool]
    exam_weight: Mapped[float | None]
    # Where the topic is named.
    chunk_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document_chunks.id", ondelete="SET NULL")
    )
    # The student's own changes are kept when the map is built again.
    edited: Mapped[bool] = mapped_column(default=False)
    removed: Mapped[bool] = mapped_column(default=False)


class TopicSource(Record, Base):
    """A passage that explains a topic, with the words that show it."""

    __tablename__ = "topic_sources"
    __table_args__ = (
        _owned("topic_id", "topics"),
        _owned("chunk_id", "document_chunks"),
        UniqueConstraint("topic_id", "chunk_id"),
        Index("ix_topic_sources_chunk_id", "chunk_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    topic_id: Mapped[uuid.UUID]
    chunk_id: Mapped[uuid.UUID]
    concept: Mapped[str] = mapped_column(String(200))
    quote: Mapped[str] = mapped_column(String(600))


class TopicRelationship(Record, Base):
    """`from_topic` should be learned before `to_topic`."""

    __tablename__ = "topic_relationships"
    __table_args__ = (
        _owned("from_topic", "topics"),
        _owned("to_topic", "topics"),
        UniqueConstraint("from_topic", "to_topic"),
        Index("ix_topic_relationships_to_topic", "to_topic"),
        CheckConstraint("from_topic <> to_topic", name="two_topics"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    from_topic: Mapped[uuid.UUID]
    to_topic: Mapped[uuid.UUID]
    status: Mapped[LinkStatus] = mapped_column(_text_enum(LinkStatus, "status"))
    reason: Mapped[str] = mapped_column(String(300))
    chunk_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document_chunks.id", ondelete="SET NULL")
    )
    decided: Mapped[bool] = mapped_column(default=False)


class TopicConflict(Record, Base):
    """Two passages that seem to disagree. A suggestion for the student to check."""

    __tablename__ = "topic_conflicts"
    __table_args__ = (
        _owned("topic_id", "topics"),
        _owned("chunk_a", "document_chunks"),
        _owned("chunk_b", "document_chunks"),
        Index("ix_topic_conflicts_topic_id", "topic_id"),
        Index("ix_topic_conflicts_chunk_a", "chunk_a"),
        Index("ix_topic_conflicts_chunk_b", "chunk_b"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    topic_id: Mapped[uuid.UUID]
    chunk_a: Mapped[uuid.UUID]
    chunk_b: Mapped[uuid.UUID]
    quote_a: Mapped[str] = mapped_column(String(600))
    quote_b: Mapped[str] = mapped_column(String(600))
    explanation: Mapped[str] = mapped_column(String(500))
    dismissed: Mapped[bool] = mapped_column(default=False)
