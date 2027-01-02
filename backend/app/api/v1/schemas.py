import enum
import uuid
from datetime import date, datetime
from decimal import Decimal
from itertools import pairwise
from typing import Annotated, Literal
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

from app.db.models import (
    Activity,
    ApprovalStatus,
    CallStatus,
    Category,
    Confidence,
    Depth,
    ExamFormat,
    Level,
    LinkStatus,
    MarkedBy,
    Mode,
    NoticeType,
    Paper,
    PlanStatus,
    QuestionType,
    ReadMethod,
    Role,
    RunStatus,
    Speaker,
    Stage,
    Status,
    TaskStatus,
    TrainingStatus,
    Trigger,
)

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
    # The student is 18 or older and accepts the terms of use. Both are needed to register.
    is_adult: Literal[True]
    accepts_terms: Literal[True]


class EmailIn(Input):
    email: EmailStr


class TokenIn(Input):
    token: Annotated[str, Field(max_length=200)]


class ResetIn(TokenIn):
    password: Annotated[str, Field(min_length=10, max_length=128)]


class PasswordIn(Input):
    current: Annotated[str, Field(min_length=1, max_length=128)]
    new: Annotated[str, Field(min_length=10, max_length=128)]


class TermsIn(Input):
    is_adult: Literal[True]
    accepts_terms: Literal[True]


class SiteOut(Output):
    """What a visitor may know about this server."""

    operator_name: str
    operator_contact: str
    signups_open: bool
    sends_email: bool
    free_key: bool
    price_pkr: int
    pass_days: int
    trial_days: int
    pays_online: bool
    test_payments: bool


class CheckoutOut(Output):
    url: str
    tracker: str


class PaidIn(Input):
    tracker: Annotated[str, Field(max_length=80)]


class PaidOut(Output):
    paid: bool


class DayOut(Output):
    day: date
    counts: dict[str, int]


class OverviewOut(Output):
    problems: list[str]
    students: int
    samples: int
    new_this_week: int
    active_today: int
    paying: int
    income_pkr: int
    ai_used: int
    ai_allowed: int
    waiting_jobs: int
    last_backup: datetime | None
    model: str | None
    days: list[DayOut]


class AccountOut(Output):
    id: uuid.UUID
    email: str
    full_name: str
    created_at: datetime
    email_confirmed_at: datetime | None
    access_until: datetime | None
    closed_at: datetime | None
    role: Role
    sample: bool


class AccountsOut(Output):
    items: list[AccountOut]
    total: int


class AccountPatch(Patch):
    _required = ("closed", "add_days")
    closed: bool | None = None
    add_days: Annotated[int, Field(ge=-366, le=366)] | None = None


class SampleOut(Output):
    id: uuid.UUID
    full_name: str
    email: str
    registration: str
    programme: str
    semester: int
    courses: int
    answers: int
    cgpa: float | None
    readiness: float | None


class SemesterSize(Output):
    semester: int
    students: int


class SampleSummary(Output):
    students: int
    courses: int
    answers: int
    cgpa: float | None
    readiness: float | None
    semesters: list[SemesterSize]
    programmes: list[str]


class MainAccount(Output):
    id: uuid.UUID
    full_name: str


class SamplesOut(Output):
    items: list[SampleOut]
    total: int
    summary: SampleSummary
    main: MainAccount | None = Field(description="The demo student, to go back to")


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
    email_confirmed: bool
    must_confirm_email: bool
    terms_accepted: bool
    access_until: datetime | None
    sample: bool = Field(description="An invented student")
    sees_samples: bool = Field(description="May open the list of invented students")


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
    # True if Google may use what is sent and people there may read it.
    free_key: bool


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
    # Only while it is being read.
    pages_read: int | None = None
    pages_total: int | None = None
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
    unread: int  # waiting or being read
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


class ConversationIn(Input):
    topic_id: uuid.UUID | None = None
    depth: Depth = Depth.standard


class ConversationPatch(Input):
    depth: Depth


class ConversationOut(Output):
    id: uuid.UUID
    title: str
    depth: Depth
    topic_id: uuid.UUID | None
    created_at: datetime


class MessageIn(Input):
    text: Annotated[str, _name(2000)]


class ParagraphOut(Output):
    text: str
    # Empty if the document was deleted or changed later.
    sources: list[PassageRef]


class MessageOut(Output):
    id: uuid.UUID
    speaker: Speaker
    # For an answer: only what the student's documents support. Empty if they do not answer it.
    paragraphs: list[ParagraphOut]
    general: str | None


KEYED = {QuestionType.mcq, QuestionType.true_false, QuestionType.blank}


class AssessmentIn(Input):
    """A quiz adapts if `level` is left out. An exam then mixes the levels."""

    mode: Mode
    # Leave out for all topics that have material.
    topic_ids: Annotated[list[uuid.UUID], Field(max_length=80)] = []
    types: Annotated[list[QuestionType], Field(min_length=1, max_length=8)] = [QuestionType.mcq]
    level: Level | None = None
    question_count: Annotated[int, Field(ge=3, le=20)] = 10
    minutes: Annotated[int, Field(ge=5, le=240)] | None = None
    # Imitates this kind of graded work, which then decides the question types and the time.
    paper: Paper | None = None

    @model_validator(mode="after")
    def _fits_mode(self):  # type: ignore[no-untyped-def]
        if self.paper:
            if self.mode != Mode.mock:
                raise ValueError("Graded work is practised as an exam")
            return self
        if self.mode == Mode.mock and self.minutes is None:
            raise ValueError("Choose how long the exam takes")
        if self.mode != Mode.mock and self.minutes is not None:
            raise ValueError("Only an exam has a time limit")
        if self.mode == Mode.quiz and not set(self.types) <= KEYED:
            raise ValueError("Written answers are marked at the end, so they need an exam")
        return self


class AssessmentOut(Output):
    id: uuid.UUID
    mode: Mode
    stage: Stage
    note: str | None
    level: Level | None
    types: list[QuestionType]
    question_count: int
    minutes: int | None
    paper: Paper | None
    created_at: datetime
    started_at: datetime | None
    submitted_at: datetime | None
    answered: int = 0
    # Only after the test is finished.
    marks: float | None = None
    max_marks: float | None = None


class QuestionOut(Output):
    item_id: uuid.UUID
    position: int
    topic: str
    type: QuestionType
    level: Level
    body: str
    options: list[str]
    max_marks: int
    answer: str | None


class AssessmentDetail(AssessmentOut):
    seconds_left: int | None = None
    # The questions of a running diagnostic test or exam. A quiz gives them one by one.
    questions: list[QuestionOut] = []


class PointOut(Output):
    point: str
    marks: float
    evidence: str


class ReviewOut(Output):
    reason: str
    old_marks: float
    new_marks: float


class MarkedOut(QuestionOut):
    answer_id: uuid.UUID
    marks: float
    marked_by: MarkedBy
    confidence: Confidence | None
    feedback: str | None
    misconception: str | None
    points: list[PointOut]
    correct_answer: str | None
    explanation: str
    source: PassageRef | None
    review: ReviewOut | None


class NextOut(Output):
    # Empty when the quiz is over.
    question: QuestionOut | None


class AnswerIn(Input):
    text: Annotated[str, Field(max_length=20_000)]
    response_ms: Annotated[int, Field(ge=0, le=86_400_000)]


class SavedOut(Output):
    # Only in a quiz, where each answer is marked at once.
    marked: MarkedOut | None
    finished: bool


class TopicResult(Output):
    topic_id: uuid.UUID
    name: str
    questions: int
    marks: float
    max_marks: float


class ResultOut(Output):
    assessment: AssessmentOut
    # True if any mark was estimated by AI.
    estimated: bool
    topics: list[TopicResult]
    questions: list[MarkedOut]


class ReviewIn(Input):
    reason: Annotated[str, _name(1000)]


class MasteryPoint(Output):
    probability: float
    low: float
    high: float
    answers_used: int
    predicted_at: datetime


class TopicMastery(Output):
    topic_id: uuid.UUID
    name: str
    # False means that `now` is too weak to be shown as a number.
    enough: bool
    now: MasteryPoint | None
    history: list[MasteryPoint]


class MasteryOut(Output):
    # True while the newest answers are not in the predictions yet.
    outdated: bool
    model: str | None
    answers_needed: int
    topics: list[TopicMastery]


# --- Training of the model ---------------------------------------------------------------


class ModelScore(Output):
    brier: float
    roc_auc: float
    accuracy: float
    # The share of right answers that was predicted, and the one that came.
    expected: float
    happened: float


class TrainingGain(Output):
    value: float
    low: float
    high: float


class TrainingRound(Output):
    round: int
    # The error for the students in the training, and for those who were left out of it
    seen: float
    unseen: float


class TrainingResult(Output):
    rounds: int
    before: ModelScore
    after: ModelScore
    gain: TrainingGain
    better: bool
    curve: list[TrainingRound]
    inputs: dict[str, float]


class TrainingRunOut(Output):
    id: uuid.UUID
    created_at: datetime
    finished_at: datetime | None
    status: TrainingStatus
    base: str
    students: int
    answers: int
    used: bool
    result: TrainingResult | None


class RealTestStep(Output):
    students: int
    roc_auc: float
    brier: float
    accuracy: float
    expected: float


class RealTest(Output):
    """The same training with real university students in the place of the app's own."""

    tested_students: int
    tested_answers: int
    before: ModelScore
    steps: list[RealTestStep]


class ModelPage(Output):
    # Empty while the prediction service does not answer
    base: str | None
    metrics: dict[str, float]
    test: RealTest | None
    # Empty while the tested model is used as it is
    learned_from: int | None
    allowed: bool
    own_answers: int
    students: int
    answers: int
    students_needed: int
    answers_needed: int
    runs: list[TrainingRunOut]
    practice: TrainingRunOut | None


class PracticeTrainingIn(Input):
    students: Literal[15, 60, 150]


# --- Cards -----------------------------------------------------------------------------


class CardOut(Output):
    """Both sides of a card: a wrong answer, or a sentence from the notes."""

    question_id: uuid.UUID | None = None
    topic_id: uuid.UUID
    chunk_id: uuid.UUID | None = None
    topic: str
    # Empty for a sentence from the notes.
    type: QuestionType | None = None
    front: str
    options: list[str] = []
    # The option number, "true" or "false", where the app can tell if the choice is right.
    key: str | None = None
    answer: str
    explanation: str | None = None
    # What the student answered, and the mistake behind it.
    given: str | None = None
    misconception: str | None = None
    learned: bool
    source: PassageRef | None


class DeckOut(Output):
    today: list[CardOut]
    waiting: int
    learned: int
    total: int


class CardIn(Input):
    question_id: uuid.UUID | None = None
    topic_id: uuid.UUID | None = None
    chunk_id: uuid.UUID | None = None
    right: bool

    @model_validator(mode="after")
    def _one_kind(self):  # type: ignore[no-untyped-def]
        if bool(self.question_id) == bool(self.topic_id and self.chunk_id):
            raise ValueError("Name one question or one sentence")
        return self


class CardDue(Output):
    due_on: date


class CardsWaiting(Output):
    course_id: uuid.UUID
    course: str
    waiting: int


# --- Study plan ------------------------------------------------------------------------


class TaskOut(Output):
    id: uuid.UUID
    topic_id: uuid.UUID | None
    # Empty for a mock exam of the whole course.
    topic: str | None
    activity: Activity
    due_on: date
    minutes: int
    status: TaskStatus
    evidence: str
    advice: str | None
    interval_days: int | None
    missed_on: date | None
    proven: bool


class StudyPassage(PassageRef):
    concept: str
    heading: str | None
    text: str


class TopicRef(Output):
    id: uuid.UUID
    name: str


class StudyOut(Output):
    """What a student needs to do one task."""

    course_id: uuid.UUID
    task: TaskOut
    passages: list[StudyPassage]
    learn_first: list[TopicRef]
    next: TaskOut | None


class PlanOut(Output):
    id: uuid.UUID
    version: int
    status: PlanStatus
    reason: str
    exam_on: date
    goal: float
    left_out: list[str]
    large_because: list[str]
    activated_at: datetime | None
    tasks: list[TaskOut]


class ApprovalOut(Output):
    id: uuid.UUID
    plan_id: uuid.UUID
    execution_id: uuid.UUID | None
    course_id: uuid.UUID
    status: ApprovalStatus
    expires_at: datetime


class PlanPage(Output):
    today: date
    # Why no plan can be made now, in words for the student.
    problem: str | None
    # The exam date, target, daily time or results changed since the plan was made.
    outdated: bool
    can_undo: bool
    # Agents that work on this course now. An approved plan becomes active at the end of a run.
    working_run_id: uuid.UUID | None
    active: PlanOut | None
    proposal: PlanOut | None
    approval: ApprovalOut | None


class TaskPatch(Input):
    status: TaskStatus | None = None
    due_on: date | None = None


class ApprovalIn(Input):
    approve: bool


class TodayTask(TaskOut):
    course_id: uuid.UUID
    course: str


# --- Agents ----------------------------------------------------------------------------


class RunIn(Input):
    goal: Annotated[str, _name(600)]


class ReplyIn(Input):
    text: Annotated[str, _name(1000)]


class CallOut(Output):
    id: uuid.UUID
    position: int
    agent: str
    tool: str
    reason: str
    status: CallStatus
    summary: str
    attempts: int
    verified: bool | None
    created_at: datetime


class RunOut(Output):
    id: uuid.UUID
    course_id: uuid.UUID
    goal: str
    trigger: Trigger
    status: RunStatus
    question: str | None
    note: str | None
    created_at: datetime
    status_at: datetime


class OutcomeLine(Output):
    status: CallStatus
    text: str


class RunDetail(RunOut):
    outcome: list[OutcomeLine]
    calls: list[CallOut]
    approval: ApprovalOut | None


# --- Readiness and notifications -------------------------------------------------------


class ReadinessPoint(Output):
    score: float | None
    low: float
    high: float
    coverage: float
    created_at: datetime


class ReadinessPart(Output):
    topic_id: uuid.UUID
    name: str
    share: float  # of the exam, 0 to 1
    # Empty without enough answers. Then the topic gives no points and is not in the score.
    probability: float | None
    points: float | None


class ReadinessOut(Output):
    # Empty while too little of the exam has enough answers. Then only the range is meant.
    score: float | None
    low: float
    high: float
    coverage: float
    target: float | None
    missing: list[str]
    # How the score is made up, the largest share first. The points add up to the score.
    parts: list[ReadinessPart]
    history: list[ReadinessPoint]


class NoticeOut(Output):
    id: uuid.UUID
    type: NoticeType
    body: str
    path: str
    created_at: datetime
    read_at: datetime | None


class CourseReadiness(Output):
    course_id: uuid.UUID
    course: str
    score: float | None
    low: float
    high: float
    target: float | None
    weakest: str | None
    strongest: str | None


# --- History and the account -----------------------------------------------------------


class EventOut(Output):
    at: datetime
    kind: Literal["test", "plan", "task", "document"]
    course: str
    text: str
    path: str


class DeleteIn(Input):
    password: str = Field(max_length=200)


# --- Marks and grades ------------------------------------------------------------------

PartKind = Literal[
    "quiz", "assignment", "midterm", "final", "other",
    "lab_assignment", "lab_midterm", "lab_final", "lab_other",
]  # fmt: skip
Percent = Annotated[float, Field(ge=0, le=100)]
Letter = Annotated[str, _name(3)]


class Band(Input):
    letter: Letter
    lowest: Percent
    points: Annotated[float, Field(ge=0, le=5)]


class Mark(Input):
    got: Annotated[float, Field(ge=0, le=1000)] | None = None
    out_of: Annotated[float, Field(gt=0, le=1000)]

    @model_validator(mode="after")
    def _fits(self):  # type: ignore[no-untyped-def]
        if self.got is not None and self.got > self.out_of:
            raise ValueError("The marks are higher than the most that is possible")
        return self


class GradedPart(Input):
    """One row of a marking scheme, such as four quizzes that count 15% together."""

    kind: PartKind
    name: Annotated[str, _name(60)]
    weight: Percent  # of the theory, or of the lab
    marks: Annotated[list[Mark], Field(min_length=1, max_length=20)]


Parts = Annotated[list[GradedPart], Field(max_length=20)]


def _check_weights(parts: list[GradedPart], lab: bool) -> None:
    chosen = [p.weight for p in parts if p.kind.startswith("lab_") == lab]
    if abs(sum(chosen) - 100) > 0.01:
        where = "lab" if lab else "theory"
        raise ValueError(f"The parts of the {where} must add up to 100%, not {sum(chosen):g}%")


class EarlierSemester(Input):
    name: Annotated[str, _name(80)]
    credits: Annotated[int, Field(ge=1, le=60)]
    gpa: Annotated[float, Field(ge=0, le=5)]


class GradingIn(Input):
    name: Annotated[str, _name(80)]
    bands: Annotated[list[Band], Field(min_length=2, max_length=20)]
    rounds: bool
    passes_apart: bool
    parts: Parts
    earlier: Annotated[list[EarlierSemester], Field(max_length=20)] = []
    degree_credits: Annotated[int, Field(ge=1, le=400)] | None = None
    target_cgpa: Annotated[float, Field(ge=0, le=5)] | None = None

    @model_validator(mode="after")
    def _is_a_scale(self):  # type: ignore[no-untyped-def]
        if len({b.letter for b in self.bands}) != len(self.bands):
            raise ValueError("Each grade can be in the scale only once")
        for better, worse in pairwise(self.bands):
            if better.lowest <= worse.lowest or better.points < worse.points:
                raise ValueError("The grades must go from the best to the worst")
        if self.bands[-1].lowest != 0:
            raise ValueError("The last grade must start at 0%")
        _check_weights(self.parts, lab=False)
        _check_weights(self.parts, lab=True)
        return self


class GradingOut(Output):
    name: str
    bands: list[Band]
    rounds: bool
    passes_apart: bool
    parts: list[GradedPart]
    earlier: list[EarlierSemester]
    degree_credits: int | None
    target_cgpa: float | None
    saved: bool = False  # false while these are the rules of COMSATS that everyone starts with


class CourseMarksIn(Input):
    theory_credits: Annotated[int, Field(ge=0, le=12)]
    lab_credits: Annotated[int, Field(ge=0, le=12)]
    lab_share: Percent
    parts: Parts
    target: Letter | None = None
    final_grade: Letter | None = None

    @model_validator(mode="after")
    def _adds_up(self):  # type: ignore[no-untyped-def]
        if self.theory_credits + self.lab_credits == 0:
            raise ValueError("A course has at least one credit hour")
        if not self.lab_credits and self.lab_share:
            raise ValueError("Without lab credit hours the lab cannot count")
        if self.lab_share < 100:
            _check_weights(self.parts, lab=False)
        if self.lab_share:
            _check_weights(self.parts, lab=True)
        elif any(p.kind.startswith("lab_") for p in self.parts):
            raise ValueError("Without a lab there can be no lab marks")
        return self


class CourseMarksOut(Output):
    course_id: uuid.UUID
    theory_credits: int
    lab_credits: int
    lab_share: float
    parts: list[GradedPart]
    target: str | None
    final_grade: str | None
    saved: bool = False


class ExamPrediction(Output):
    """All numbers are out of 100. Four out of five students are expected in the range."""

    model: str
    mark: float
    low: float
    high: float
    mean_error: float


class PaperOut(Output):
    """What a practice test of this kind holds."""

    paper: Paper
    minutes: int | None  # empty for work without a clock
    shortest: int | None
    counts: dict[QuestionType, int]
    # Documents of this kind show how the teacher asks. There can be none.
    like: Category
    examples: int
