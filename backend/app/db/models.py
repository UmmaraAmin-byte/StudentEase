import enum
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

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
    true,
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


class Speaker(enum.StrEnum):
    student = "student"
    assistant = "assistant"


class Depth(enum.StrEnum):
    simple = "simple"
    standard = "standard"
    advanced = "advanced"


class Mode(enum.StrEnum):
    quiz = "quiz"  # one question at a time, marked at once, adapts
    diagnostic = "diagnostic"  # one or two questions on every topic
    mock = "mock"  # timed, marked at the end


class Stage(enum.StrEnum):
    preparing = "preparing"
    ready = "ready"
    in_progress = "in_progress"
    marking = "marking"
    finished = "finished"
    failed = "failed"  # the questions could not be made


class QuestionType(enum.StrEnum):
    mcq = "mcq"
    true_false = "true_false"
    blank = "blank"
    short = "short"
    long = "long"
    scenario = "scenario"
    programming = "programming"
    project = "project"  # a practical task for one sitting, as in a lab exam


class Paper(enum.StrEnum):
    """What a course is graded by. A practice test can imitate each of them."""

    quiz = "quiz"
    assignment = "assignment"
    midterm = "midterm"
    final = "final"
    lab_assignment = "lab_assignment"
    lab_midterm = "lab_midterm"
    lab_final = "lab_final"


class Level(enum.StrEnum):
    easy = "easy"
    medium = "medium"
    difficult = "difficult"


class MarkedBy(enum.StrEnum):
    key = "key"  # only these can later train the model
    ai = "ai"
    empty = "empty"  # nothing was answered


class Confidence(enum.StrEnum):
    high = "high"
    medium = "medium"
    low = "low"


class Activity(enum.StrEnum):
    read = "read"
    practice = "practice"
    revise = "revise"
    mock = "mock"


class PlanStatus(enum.StrEnum):
    draft = "draft"
    active = "active"
    replaced = "replaced"
    declined = "declined"


class TaskStatus(enum.StrEnum):
    todo = "todo"
    done = "done"
    skipped = "skipped"


class RunStatus(enum.StrEnum):
    queued = "queued"
    running = "running"
    waiting_approval = "waiting_approval"
    waiting_student = "waiting_student"
    finished = "finished"
    stopped = "stopped"  # a limit was reached. It can be resumed.
    failed = "failed"
    cancelled = "cancelled"


class Trigger(enum.StrEnum):
    student = "student"
    assessment = "assessment"


class CallStatus(enum.StrEnum):
    running = "running"
    done = "done"
    failed = "failed"
    refused = "refused"  # a rule did not allow it
    declined = "declined"  # the student said no


class ApprovalStatus(enum.StrEnum):
    pending = "pending"
    approved = "approved"
    declined = "declined"
    expired = "expired"


class NoticeType(enum.StrEnum):
    approval = "approval"
    question = "question"
    run_finished = "run_finished"
    tasks_moved = "tasks_moved"
    plan_outdated = "plan_outdated"
    exam_soon = "exam_soon"
    tasks_today = "tasks_today"


class LinkPurpose(enum.StrEnum):
    confirm = "confirm"  # the email address belongs to the student
    reset = "reset"  # a new password


class DraftStage(enum.StrEnum):
    preparing = "preparing"
    ready = "ready"
    failed = "failed"


class PaymentStatus(enum.StrEnum):
    started = "started"
    paid = "paid"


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
    email_confirmed_at: Mapped[datetime | None]
    # The version of the terms that was accepted. An older one must be accepted again.
    terms_version: Mapped[str | None] = mapped_column(String(20))
    terms_accepted_at: Mapped[datetime | None]
    # Paid until this time. The free trial is counted from created_at.
    paid_until: Mapped[datetime | None]
    # Set by an administrator. The student can no longer log in.
    closed_at: Mapped[datetime | None]


class SampleStudent(Base):
    """Marks an account whose student is invented, with the facts for the list of all of them.

    It is no private data of anybody, so the owner's column has another name and the table has no
    row-level security.
    """

    __tablename__ = "sample_students"

    student_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    number: Mapped[int] = mapped_column(unique=True)
    registration: Mapped[str] = mapped_column(String(20))
    programme: Mapped[str] = mapped_column(String(160))
    semester: Mapped[int]
    courses: Mapped[int]
    answers: Mapped[int]
    cgpa: Mapped[float | None]  # of the finished semesters
    readiness: Mapped[float | None]  # the average of the courses that have a score


class EmailLink(Record, Base):
    """A link sent by email. Only its hash is kept, and it works once."""

    __tablename__ = "email_links"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    purpose: Mapped[LinkPurpose] = mapped_column(_text_enum(LinkPurpose, "purpose"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]


class Payment(Record, Base):
    """One attempt to buy a pass. It stays after the account is deleted, without the student,
    because the business must keep its sales."""

    __tablename__ = "payments"

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    tracker: Mapped[str] = mapped_column(String(80), unique=True)
    amount: Mapped[int]  # in paisa, as Safepay counts
    days: Mapped[int]
    environment: Mapped[str] = mapped_column(String(20))
    status: Mapped[PaymentStatus] = mapped_column(_text_enum(PaymentStatus, "status"))
    paid_at: Mapped[datetime | None]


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


class GradingRules(Record, Base):
    """How the student's university turns marks into grades, and the semesters before the app."""

    __tablename__ = "grading_rules"
    __table_args__ = (UniqueConstraint("user_id"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(80))
    # Each has a letter, the lowest percentage for it and its grade points. The best comes first.
    bands: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    rounds: Mapped[bool]  # 79.5 counts as 80
    # A course with a lab is failed if either its theory or its lab is failed.
    passes_apart: Mapped[bool]
    # What a new course is graded by, in the form of `CourseMarks.parts` without marks.
    parts: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    earlier: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    degree_credits: Mapped[int | None]
    target_cgpa: Mapped[float | None]


class CourseMarks(Record, Base):
    """The marks that the teacher gave in one course, and what each of them counts."""

    __tablename__ = "course_marks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["course_id", "user_id"], ["courses.id", "courses.user_id"], ondelete="CASCADE"
        ),
        UniqueConstraint("course_id"),
        CheckConstraint("lab_share BETWEEN 0 AND 100", name="lab_share_range"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    course_id: Mapped[uuid.UUID]
    theory_credits: Mapped[int]
    lab_credits: Mapped[int]
    lab_share: Mapped[float]  # the percentage of the course that the lab counts
    parts: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    target: Mapped[str | None] = mapped_column(String(3))
    # The grade on the transcript. It counts instead of the marks.
    final_grade: Mapped[str | None] = mapped_column(String(3))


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
    # True if it was given while Google could use what is sent. A permission for a paid key, where
    # Google may not, does not cover a free one.
    free_key: Mapped[bool] = mapped_column(server_default=true())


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


class Conversation(Record, Base):
    __tablename__ = "conversations"
    __table_args__ = (
        _owned("course_id", "courses"),
        UniqueConstraint("id", "user_id"),
        Index("ix_conversations_course_id", "course_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    course_id: Mapped[uuid.UUID]
    topic_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("topics.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(120))
    depth: Mapped[Depth] = mapped_column(_text_enum(Depth, "depth"))


class Message(Record, Base):
    """An answer keeps what the documents say apart from general knowledge."""

    __tablename__ = "messages"
    __table_args__ = (
        _owned("conversation_id", "conversations"),
        UniqueConstraint("id", "user_id"),
        UniqueConstraint("conversation_id", "position"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    conversation_id: Mapped[uuid.UUID]
    position: Mapped[int]
    speaker: Mapped[Speaker] = mapped_column(_text_enum(Speaker, "speaker"))
    # The question, or the paragraphs that the documents support. Empty if there are none.
    paragraphs: Mapped[list[str]] = mapped_column(JSONB)
    general: Mapped[str | None] = mapped_column(Text)


class Citation(Record, Base):
    """It names the page and not the passage, because reading a file again makes new passages."""

    __tablename__ = "message_citations"
    __table_args__ = (
        _owned("message_id", "messages"),
        _owned("material_id", "course_materials"),
        Index("ix_message_citations_message_id", "message_id"),
        Index("ix_message_citations_material_id", "material_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    message_id: Mapped[uuid.UUID]
    paragraph: Mapped[int]
    material_id: Mapped[uuid.UUID]
    page_no: Mapped[int]
    page_label: Mapped[str] = mapped_column(String(120))
    quote: Mapped[str] = mapped_column(String(600))


class Question(Record, Base):
    __tablename__ = "questions"
    __table_args__ = (
        _owned("course_id", "courses"),
        _owned("topic_id", "topics"),
        UniqueConstraint("id", "user_id"),
        Index("ix_questions_course_id", "course_id"),
        Index("ix_questions_topic_id", "topic_id"),
        Index("ix_questions_material_id", "material_id"),
        CheckConstraint("max_marks BETWEEN 1 AND 20", name="max_marks_range"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    course_id: Mapped[uuid.UUID]
    topic_id: Mapped[uuid.UUID]
    type: Mapped[QuestionType] = mapped_column(_text_enum(QuestionType, "type"))
    level: Mapped[Level] = mapped_column(_text_enum(Level, "level"))
    body: Mapped[str] = mapped_column(Text)
    options: Mapped[list[str]] = mapped_column(JSONB, default=list)
    # The mistake behind each option. Empty for the right one.
    misconceptions: Mapped[list[str]] = mapped_column(JSONB, default=list)
    # Accepted answers: an option number, "true" or "false", or words. Empty for written answers.
    answer_key: Mapped[list[str]] = mapped_column(JSONB, default=list)
    # One mark for each point.
    rubric: Mapped[list[str]] = mapped_column(JSONB, default=list)
    explanation: Mapped[str] = mapped_column(Text)  # for written answers, a model answer
    max_marks: Mapped[int]
    # Empty after the student deletes the document.
    material_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("course_materials.id", ondelete="SET NULL")
    )
    page_no: Mapped[int]
    page_label: Mapped[str] = mapped_column(String(120))
    quote: Mapped[str] = mapped_column(String(600))
    llm_model: Mapped[str] = mapped_column(String(80))


class Assessment(Record, Base):
    __tablename__ = "assessments"
    __table_args__ = (
        _owned("course_id", "courses"),
        UniqueConstraint("id", "user_id"),
        Index("ix_assessments_course_id", "course_id"),
        CheckConstraint("minutes BETWEEN 5 AND 240", name="minutes_range"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    course_id: Mapped[uuid.UUID]
    mode: Mapped[Mode] = mapped_column(_text_enum(Mode, "mode"))
    stage: Mapped[Stage] = mapped_column(_text_enum(Stage, "stage"))
    stage_at: Mapped[datetime] = mapped_column(server_default=func.now())
    # Why it failed, or what is different from what was asked.
    note: Mapped[str | None] = mapped_column(String(300))
    # Empty means the level follows the answers, or a mix in an exam.
    level: Mapped[Level | None] = mapped_column(_text_enum(Level, "level"))
    types: Mapped[list[str]] = mapped_column(JSONB)
    topic_ids: Mapped[list[str]] = mapped_column(JSONB)
    question_count: Mapped[int]
    minutes: Mapped[int | None]
    # The graded work that this test imitates. Empty for free practice.
    paper: Mapped[Paper | None] = mapped_column(_text_enum(Paper, "paper"))
    started_at: Mapped[datetime | None]
    deadline_at: Mapped[datetime | None]
    submitted_at: Mapped[datetime | None]
    # The agent step that made it. A repeated step finds the test instead of making another.
    tool_call_id: Mapped[uuid.UUID | None] = mapped_column(unique=True)


class AssessmentItem(Record, Base):
    __tablename__ = "assessment_items"
    __table_args__ = (
        _owned("assessment_id", "assessments"),
        _owned("question_id", "questions"),
        UniqueConstraint("id", "user_id"),
        UniqueConstraint("assessment_id", "position"),
        # A question is asked once, so an answer always shows knowledge and not memory of the test.
        UniqueConstraint("question_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    assessment_id: Mapped[uuid.UUID]
    question_id: Mapped[uuid.UUID]
    position: Mapped[int]


class Answer(Record, Base):
    """The answer and its mark share one row, so one can never be saved without the other."""

    __tablename__ = "student_answers"
    __table_args__ = (
        _owned("item_id", "assessment_items"),
        UniqueConstraint("id", "user_id"),
        UniqueConstraint("item_id"),
        CheckConstraint("marks >= 0", name="marks_not_negative"),
        CheckConstraint("(marks IS NULL) = (marked_by IS NULL)", name="marks_with_marker"),
        Index("ix_student_answers_user_answered", "user_id", "answered_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    item_id: Mapped[uuid.UUID]
    text: Mapped[str] = mapped_column(Text)
    answered_at: Mapped[datetime] = mapped_column(server_default=func.now())
    response_ms: Mapped[int]
    # Empty until it is marked.
    marks: Mapped[float | None]
    marked_by: Mapped[MarkedBy | None] = mapped_column(_text_enum(MarkedBy, "marked_by"))
    confidence: Mapped[Confidence | None] = mapped_column(_text_enum(Confidence, "confidence"))
    feedback: Mapped[str | None] = mapped_column(Text)
    misconception: Mapped[str | None] = mapped_column(String(300))
    # For each rubric point: its marks and the words of the answer that earned them.
    points: Mapped[list[dict[str, object]]] = mapped_column(JSONB, default=list)


class GradeReview(Record, Base):
    """The student disagreed with an estimated mark, and it was marked again."""

    __tablename__ = "grade_reviews"
    __table_args__ = (_owned("answer_id", "student_answers"), UniqueConstraint("answer_id"))

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    answer_id: Mapped[uuid.UUID]
    reason: Mapped[str] = mapped_column(String(1000))
    old_marks: Mapped[float]
    new_marks: Mapped[float]


class ModelVersion(Record, Base):
    """A model that gave at least one stored prediction. It holds nothing about students."""

    __tablename__ = "model_versions"

    name: Mapped[str] = mapped_column(String(80))
    fingerprint: Mapped[str] = mapped_column(String(64), unique=True)
    metrics: Mapped[dict[str, float]] = mapped_column(JSONB)


class Mastery(Record, Base):
    """The chance of answering a medium question on the topic right. Recalculated, never edited."""

    __tablename__ = "student_topic_mastery"
    __table_args__ = (
        _owned("topic_id", "topics"),
        UniqueConstraint("topic_id"),
        CheckConstraint(
            "0 <= low AND low <= probability AND probability <= high AND high <= 1", name="in_order"
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    topic_id: Mapped[uuid.UUID]
    probability: Mapped[float]
    low: Mapped[float]
    high: Mapped[float]
    answers_used: Mapped[int]
    model_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("model_versions.id"))
    predicted_at: Mapped[datetime]


class MasteryHistory(Record, Base):
    """One row each time a new answer on the topic changed the prediction."""

    __tablename__ = "mastery_history"
    __table_args__ = (
        _owned("topic_id", "topics"),
        Index("ix_mastery_history_topic_predicted", "topic_id", "predicted_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    topic_id: Mapped[uuid.UUID]
    probability: Mapped[float]
    low: Mapped[float]
    high: Mapped[float]
    answers_used: Mapped[int]
    model_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("model_versions.id"))
    predicted_at: Mapped[datetime]


class TrainingInteraction(Base):
    """An answer that the student allowed for training. It has no text and no user ID.

    `student_key` is the ID of the permission. While the permission exists, it is what lets the
    student take their answers back.
    """

    __tablename__ = "training_interactions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    student_key: Mapped[uuid.UUID] = mapped_column(index=True)
    position: Mapped[int]
    topic_key: Mapped[str] = mapped_column(String(16))
    type: Mapped[str] = mapped_column(String(20))
    level: Mapped[str] = mapped_column(String(20))
    is_correct: Mapped[bool]
    seconds: Mapped[float]
    days_before: Mapped[int]  # since the answer before it. No date is kept.


class TrainingStatus(enum.StrEnum):
    running = "running"
    finished = "finished"
    failed = "failed"


class TrainingRun(Record, Base):
    """One training of the prediction model on answers of the students, or on a made-up class.

    It holds counts, measurements and the trained trees, and nothing of a single student.
    """

    __tablename__ = "training_runs"
    __table_args__ = (
        Index(
            "uq_training_runs_running",
            "practice",
            unique=True,
            postgresql_where="status = 'running'",
        ),
    )

    practice: Mapped[bool]  # with a made-up class. Never used for a student.
    status: Mapped[TrainingStatus] = mapped_column(_text_enum(TrainingStatus, "training_status"))
    base: Mapped[str] = mapped_column(String(80))  # the tested model that it started from
    base_fingerprint: Mapped[str] = mapped_column(String(64))
    students: Mapped[int]
    answers: Mapped[int]
    used: Mapped[bool] = mapped_column(default=False)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    trees: Mapped[str | None] = mapped_column(Text)
    finished_at: Mapped[datetime | None]


class AgentRun(Record, Base):
    """One goal that the agents work on. LangGraph keeps the detailed state under the same ID."""

    __tablename__ = "agent_executions"
    __table_args__ = (
        _owned("course_id", "courses"),
        UniqueConstraint("id", "user_id"),
        Index("ix_agent_executions_course_id", "course_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    course_id: Mapped[uuid.UUID]
    goal: Mapped[str] = mapped_column(String(600))
    trigger: Mapped[Trigger] = mapped_column(_text_enum(Trigger, "trigger"))
    status: Mapped[RunStatus] = mapped_column(_text_enum(RunStatus, "status"))
    status_at: Mapped[datetime] = mapped_column(server_default=func.now())
    steps: Mapped[int] = mapped_column(default=0)
    tokens: Mapped[int] = mapped_column(default=0)
    # What the agents ask the student, and why a run ended.
    question: Mapped[str | None] = mapped_column(String(500))
    answer: Mapped[str | None] = mapped_column(String(1000))
    note: Mapped[str | None] = mapped_column(String(300))
    # Built from the rows in agent_tool_calls, never written by the LLM.
    outcome: Mapped[list[dict[str, str]]] = mapped_column(JSONB, default=list)


class ToolCall(Record, Base):
    """Every request to use a tool, also the refused ones."""

    __tablename__ = "agent_tool_calls"
    __table_args__ = (
        _owned("execution_id", "agent_executions"),
        # The same step of a run can never be carried out twice.
        UniqueConstraint("execution_id", "position"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    execution_id: Mapped[uuid.UUID]
    position: Mapped[int]
    agent: Mapped[str] = mapped_column(String(40))
    tool: Mapped[str] = mapped_column(String(60))
    input: Mapped[dict[str, Any]] = mapped_column(JSONB)
    reason: Mapped[str] = mapped_column(String(300))
    status: Mapped[CallStatus] = mapped_column(_text_enum(CallStatus, "status"))
    summary: Mapped[str] = mapped_column(String(1000), default="")
    result: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    attempts: Mapped[int] = mapped_column(default=0)
    # True after the change was read back from the database. Empty for tools that change nothing.
    verified: Mapped[bool | None]


class StudyPlan(Record, Base):
    __tablename__ = "study_plans"
    __table_args__ = (
        _owned("course_id", "courses"),
        UniqueConstraint("id", "user_id"),
        UniqueConstraint("course_id", "version"),
        # A course has one plan at a time.
        Index(
            "uq_study_plans_active",
            "course_id",
            unique=True,
            postgresql_where="status = 'active'",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    course_id: Mapped[uuid.UUID]
    version: Mapped[int]
    status: Mapped[PlanStatus] = mapped_column(_text_enum(PlanStatus, "status"))
    reason: Mapped[str] = mapped_column(String(300))
    execution_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent_executions.id", ondelete="SET NULL")
    )
    # What it was made from. A plan is outdated when these are no longer true.
    exam_on: Mapped[date]
    daily_minutes: Mapped[int]
    goal: Mapped[float]
    mastery: Mapped[dict[str, float | None]] = mapped_column(JSONB)
    ranking: Mapped[list[str]] = mapped_column(JSONB)
    left_out: Mapped[list[str]] = mapped_column(JSONB, default=list)
    # Why it needs the student's approval. Empty for a small change.
    large_because: Mapped[list[str]] = mapped_column(JSONB, default=list)
    activated_at: Mapped[datetime | None]


class CardState(Record, Base):
    """When a wrong answer or a sentence from the notes comes back. Cards that were never seen
    have no row."""

    __tablename__ = "card_states"
    __table_args__ = (
        _owned("course_id", "courses"),
        _owned("question_id", "questions"),
        _owned("topic_id", "topics"),
        _owned("chunk_id", "document_chunks"),
        UniqueConstraint("question_id"),
        UniqueConstraint("topic_id", "chunk_id"),
        Index("ix_card_states_course_id", "course_id"),
        Index("ix_card_states_chunk_id", "chunk_id"),
        CheckConstraint(
            "(question_id IS NULL) = (topic_id IS NOT NULL AND chunk_id IS NOT NULL)",
            name="one_kind",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    course_id: Mapped[uuid.UUID]
    question_id: Mapped[uuid.UUID | None]
    topic_id: Mapped[uuid.UUID | None]
    chunk_id: Mapped[uuid.UUID | None]
    step: Mapped[int]  # right answers in a row
    due_on: Mapped[date]


class StudyTask(Record, Base):
    __tablename__ = "study_tasks"
    __table_args__ = (
        _owned("plan_id", "study_plans"),
        _owned("topic_id", "topics"),
        UniqueConstraint("id", "user_id"),
        Index("ix_study_tasks_plan_due", "plan_id", "due_on"),
        Index("ix_study_tasks_user_due", "user_id", "due_on"),
        Index("ix_study_tasks_topic_id", "topic_id"),
        CheckConstraint("minutes BETWEEN 5 AND 240", name="minutes_range"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    plan_id: Mapped[uuid.UUID]
    topic_id: Mapped[uuid.UUID | None]
    activity: Mapped[Activity] = mapped_column(_text_enum(Activity, "activity"))
    due_on: Mapped[date]
    minutes: Mapped[int]
    status: Mapped[TaskStatus] = mapped_column(_text_enum(TaskStatus, "status"))
    # The evidence comes from the code, the advice from the Learning Strategy agent.
    evidence: Mapped[str] = mapped_column(String(300))
    advice: Mapped[str | None] = mapped_column(String(300))
    interval_days: Mapped[int | None]
    # The day it was first planned for, if it was missed and moved.
    missed_on: Mapped[date | None]
    done_at: Mapped[datetime | None]
    # True if new answers show it. False if only the student says so.
    proven: Mapped[bool] = mapped_column(default=False)


class Approval(Record, Base):
    """A large change that waits for the student. Nothing of it is active before the answer."""

    __tablename__ = "approval_requests"
    __table_args__ = (
        _owned("plan_id", "study_plans"),
        UniqueConstraint("plan_id"),
        Index("ix_approval_requests_user_id", "user_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    plan_id: Mapped[uuid.UUID]
    execution_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent_executions.id", ondelete="SET NULL")
    )
    status: Mapped[ApprovalStatus] = mapped_column(_text_enum(ApprovalStatus, "status"))
    expires_at: Mapped[datetime]
    decided_at: Mapped[datetime | None]


class Notification(Record, Base):
    __tablename__ = "notifications"
    __table_args__ = (
        _owned("course_id", "courses"),
        Index("ix_notifications_user_created", "user_id", "created_at"),
        # The daily check can run again without repeating itself.
        UniqueConstraint("user_id", "key"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    course_id: Mapped[uuid.UUID]
    type: Mapped[NoticeType] = mapped_column(_text_enum(NoticeType, "type"))
    key: Mapped[str] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(String(300))
    # A page of the web app.
    path: Mapped[str] = mapped_column(String(200))
    read_at: Mapped[datetime | None]


class Readiness(Record, Base):
    __tablename__ = "readiness_snapshots"
    __table_args__ = (
        _owned("course_id", "courses"),
        Index("ix_readiness_snapshots_course_created", "course_id", "created_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    course_id: Mapped[uuid.UUID]
    # Empty when too little of the exam has enough answers. Then only the range is shown.
    score: Mapped[float | None]
    low: Mapped[float]
    high: Mapped[float]
    coverage: Mapped[float]
    formula_version: Mapped[int]


class AssignmentTemplate(Record, Base):
    """A student's own Word file, which every new assignment is written into."""

    __tablename__ = "assignment_templates"
    __table_args__ = (
        UniqueConstraint("id", "user_id"),
        Index("ix_assignment_templates_user_id", "user_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(120))
    # The answers begin at this paragraph or table of the file. What stands before is the cover.
    start: Mapped[int]
    # What the student decided about a line of the cover: a kind of fact, "keep" or "remove".
    choices: Mapped[dict[str, str]] = mapped_column(JSONB, default=dict)
    # Name, registration number and so on. They are the same each time.
    details: Mapped[dict[str, str]] = mapped_column(JSONB, default=dict)
    # Headings in order. "*" is the place of the questions.
    sections: Mapped[list[str]] = mapped_column(JSONB)
    with_questions: Mapped[bool] = mapped_column(default=True)
    with_references: Mapped[bool] = mapped_column(default=True)
    # The one that new assignments get. The newest choice counts.
    chosen_at: Mapped[datetime] = mapped_column(server_default=func.now())

    @property
    def prefix(self) -> str:
        return f"{self.user_id}/templates/{self.id}/"


class Assignment(Record, Base):
    __tablename__ = "assignments"
    __table_args__ = (
        _owned("course_id", "courses"),
        UniqueConstraint("id", "user_id"),
        Index("ix_assignments_course_id", "course_id"),
        Index("ix_assignments_template_id", "template_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    course_id: Mapped[uuid.UUID]
    template_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("assignment_templates.id", ondelete="SET NULL")
    )
    # The sheet with the questions, if it was uploaded. Its text is copied into `brief`.
    material_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("course_materials.id", ondelete="SET NULL"), index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    number: Mapped[str] = mapped_column(String(20), default="")
    teacher: Mapped[str] = mapped_column(String(120), default="")
    due_on: Mapped[date | None]
    brief: Mapped[str] = mapped_column(Text)
    wish: Mapped[str] = mapped_column(String(500), default="")
    stage: Mapped[DraftStage] = mapped_column(_text_enum(DraftStage, "stage"))
    stage_at: Mapped[datetime] = mapped_column(server_default=func.now())
    note: Mapped[str | None] = mapped_column(String(300))
    handed_in_at: Mapped[datetime | None]

    @property
    def prefix(self) -> str:
        return f"{self.user_id}/assignments/{self.id}/"


class AssignmentPart(Record, Base):
    """A question of the assignment, or a section such as the introduction."""

    __tablename__ = "assignment_parts"
    __table_args__ = (
        _owned("assignment_id", "assignments"),
        UniqueConstraint("id", "user_id"),
        UniqueConstraint("assignment_id", "position"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    assignment_id: Mapped[uuid.UUID]
    position: Mapped[int]
    heading: Mapped[str] = mapped_column(String(120))
    # Empty for a section that the template asks for and not the teacher.
    question: Mapped[str] = mapped_column(Text, default="")
    marks: Mapped[float | None]
    # The student's text. "[2]" in it stands for the source with that number.
    text: Mapped[str] = mapped_column(Text, default="")
    # The last text of the AI, to see whether the student changed it. Empty until it is written.
    drafted: Mapped[str | None] = mapped_column(Text)
    # The text before the AI wrote it again.
    before: Mapped[str | None] = mapped_column(Text)
    # Questions that the teacher may ask about it, with answers.
    viva: Mapped[list[dict[str, str]]] = mapped_column(JSONB, default=list)


class AssignmentSource(Record, Base):
    __tablename__ = "assignment_sources"
    __table_args__ = (
        _owned("assignment_id", "assignments"),
        _owned("material_id", "course_materials"),
        UniqueConstraint("assignment_id", "number"),
        Index("ix_assignment_sources_material_id", "material_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    assignment_id: Mapped[uuid.UUID]
    number: Mapped[int]
    material_id: Mapped[uuid.UUID]
    page_no: Mapped[int]
    page_label: Mapped[str] = mapped_column(String(120))
    quote: Mapped[str] = mapped_column(String(600))
