"""Plays one month of a student's work through the real services of the app.

Documents are really read, questions really checked, answers really marked, and the estimates
come from the trained model. Only two things are prepared: the clock, and the answers of the AI.
"""

import argparse
import io
import logging
import sys
import uuid
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import redis
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app import demo
from app.agents import runs
from app.config import get_settings
from app.db.models import (
    Assignment,
    Base,
    CourseMap,
    Depth,
    Level,
    Material,
    Mode,
    Notification,
    Paper,
    Purpose,
    Question,
    QuestionType,
    Semester,
    Stage,
    Status,
    StudyPlan,
    TaskStatus,
    Topic,
    UploadBatch,
    User,
)
from app.db.models import Course as CourseRow
from app.db.session import act_as, get_engine
from app.demo import course as prepared
from app.demo.clock import Clock, running
from app.demo.course import Course
from app.demo.script import Script, playing
from app.platform import security
from app.platform.store import get_redis
from app.services import (
    academics,
    access,
    account,
    assessments,
    assignment_templates,
    assignments,
    assistant,
    cards,
    consents,
    marks,
    materials,
    plans,
    questions,
    topics,
)
from app.services.questions import Order
from app.workers.tasks import celery_app

GOAL = "Make a study plan that gets me to my target grade."
EASIER = {Level.easy: 0.12, Level.medium: 0.0, Level.difficult: -0.15}
DAYS_OFF = (-25, -12, -6)  # on these days the student did nothing, so tasks were missed
INSTITUTION = "COMSATS University Islamabad"
# The six semesters before this one: credit hours and GPA.
EARLIER = ((17, 2.94), (18, 3.05), (17, 2.88), (18, 3.21), (17, 3.12), (18, 3.27))
SEEN_BEFORE = timedelta(days=1)  # older messages were read


class Student:
    """Acts for the demo student at the time of the clock."""

    def __init__(self, clock: Clock, script: Script) -> None:
        self.clock, self.script = clock, script
        self.id = uuid.uuid4()
        self.courses: dict[str, uuid.UUID] = {}
        self.owed: dict[tuple[uuid.UUID, str], float] = defaultdict(lambda: 0.5)
        self.started = datetime.now(UTC)

    @contextmanager
    def session(self) -> Iterator[Session]:
        with Session(get_engine(), expire_on_commit=False) as db:
            act_as(db, self.id)
            yield db
            # These rows get the time of the database, so they are moved to the time of the clock.
            act_as(db, self.id)
            db.execute(
                update(Notification)
                .where(Notification.user_id == self.id, Notification.created_at >= self.started)
                .values(created_at=self.clock.now)
            )
            db.commit()

    def sign_up(self, password: str) -> None:
        with Session(get_engine()) as db:
            user = User(
                id=self.id,
                email=demo.EMAIL,
                password_hash=security.hash_password(password),
                full_name=demo.NAME,
                time_zone=demo.ZONE,
                institution=INSTITUTION,
                programme="BS Software Engineering, semester 7",
                daily_minutes=120,
                email_confirmed_at=self.clock.now,
                # The sample account must stay open when the app asks money for a pass.
                paid_until=datetime.now(UTC) + timedelta(days=365),
            )
            access.accept_terms(user)
            db.add(user)
            db.commit()
        with self.session() as db:
            consents.update(db, self.id, {Purpose.course_llm: True})
            semester = Semester(
                user_id=self.id,
                name="Semester 7",
                starts_on=self.clock.today - timedelta(days=100),
                ends_on=self.clock.today + timedelta(days=30),
            )
            academics.save_semester(db, semester, {})
            for c in prepared.courses():
                exam = datetime.combine(
                    self.clock.today + timedelta(days=c.exam_in), datetime.min.time(), self.zone
                )
                row = CourseRow(user_id=self.id, semester_id=semester.id)
                values = {
                    "title": c.title,
                    "code": c.code,
                    "exam_at": exam + timedelta(hours=9),
                    "exam_format": c.exam_format,
                    "target_grade": c.target,
                }
                self.courses[c.code] = academics.save_course(db, row, values).id

    @property
    def zone(self) -> ZoneInfo:
        return self.clock.zone

    # --- Documents and topics ------------------------------------------------------------

    def upload(self, c: Course) -> None:
        files = prepared.files(c)
        course_id = self.courses[c.code]
        with self.session() as db:
            batch = UploadBatch(
                id=uuid.uuid4(),
                user_id=self.id,
                course_id=course_id,
                name=f"{len(files)} files",
                status=Status.ready,
            )
            db.add(batch)
            db.flush()
            rows = [
                materials.add_file(db, batch, "", name, io.BytesIO(data), len(data))
                for name, data in files
            ]
            materials.save_then_queue(db, self.id, rows)
        with self.session() as db:
            bad = db.scalars(
                select(Material.error).where(
                    Material.course_id == course_id, Material.status != Status.ready
                )
            ).all()
            if bad:
                raise SystemExit(f"{len(bad)} documents could not be read: {bad[0]}")

    def build_map(self, c: Course) -> None:
        with self.session() as db:
            topics.start_build(db, self.id, self.courses[c.code])
        with self.session() as db:
            row = db.scalars(
                select(CourseMap).where(CourseMap.course_id == self.courses[c.code])
            ).one()
            if row.status != Status.ready:
                raise SystemExit(f"The topic map was not built: {row.error}")

    def write_questions(self, c: Course) -> None:
        """All of them at once, so that each test finds one of the level it wants."""
        with self.session() as db:
            rows = db.scalars(select(Topic).where(Topic.course_id == self.courses[c.code]))
            ids = {t.name: t.id for t in rows}
            orders = [
                Order(ids[q.topic], QuestionType(q.type), Level(q.level))
                for t in c.topics
                for q in t.questions
                if not q.reserved
            ]
            made = questions.supply(db, self.id, self.courses[c.code], orders)
            if len(made) != len(orders):
                raise SystemExit(f"{len(orders) - len(made)} questions of {c.title} were refused")

    # --- Tests -----------------------------------------------------------------------------

    def prepare(
        self, c: Course, mode: Mode, count: int = 5, minutes: int | None = None
    ) -> uuid.UUID:
        kinds = [QuestionType.mcq, QuestionType.true_false]
        if mode == Mode.mock and not self.script.reserved:
            kinds += [QuestionType.short, QuestionType.scenario]
        else:
            kinds.append(QuestionType.blank)
        with self.session() as db:
            course = academics.get_course(db, self.id, self.courses[c.code])
            test_id = assessments.create(db, course, mode, [], kinds, None, count, minutes).id
        with self.session() as db:
            row = assessments.get(db, self.id, test_id)
            if mode == Mode.quiz:
                # A quiz takes its questions one by one from those that are left.
                row.question_count = count
                assessments.set_stage(row, Stage.ready)
            if row.stage != Stage.ready or row.note:
                raise SystemExit(f"A test in {c.title} is not complete: {row.note}")
        return test_id

    def prepare_paper(self, c: Course) -> None:
        """A practice lab exam that waits, from questions that no other test may take."""
        if not c.ready_paper:
            return
        self.script.reserved = True
        try:
            with self.session() as db:
                course = academics.get_course(db, self.id, self.courses[c.code])
                test_id = assessments.create(
                    db, course, Mode.mock, [], [], None, 0, None, paper=Paper(c.ready_paper)
                ).id
            with self.session() as db:
                row = assessments.get(db, self.id, test_id)
                if row.stage != Stage.ready or row.note:
                    raise SystemExit(f"The lab exam in {c.title} is not complete: {row.note}")
        finally:
            self.script.reserved = False

    def enter_marks(self) -> None:
        """The marks that the teachers gave, by the rules of COMSATS."""
        with self.session() as db:
            marks.save_rules(
                db,
                self.id,
                {
                    **marks.COMSATS,
                    "earlier": [
                        {"name": f"Semester {n}", "credits": credits, "gpa": gpa}
                        for n, (credits, gpa) in enumerate(EARLIER, 1)
                    ],
                    "degree_credits": 133,
                    "target_cgpa": 3.1,
                },
            )
            for c in prepared.courses():
                if c.code not in self.courses:
                    continue
                theory, lab = c.credits
                parts = deepcopy(marks.COMSATS["parts"])
                for part in parts:
                    for mark, got in zip(
                        part["marks"], c.graded.get(part["kind"], []), strict=False
                    ):
                        mark["got"] = got
                values = {
                    "theory_credits": theory,
                    "lab_credits": lab,
                    "lab_share": 100 * lab / (theory + lab),
                    "parts": [p for p in parts if lab or not p["kind"].startswith("lab_")],
                    "target": c.aim,
                    "final_grade": None,
                }
                marks.save(db, academics.get_course(db, self.id, self.courses[c.code]), values)

    def take(self, c: Course, test_id: uuid.UUID) -> None:
        self.clock.forward(60)
        with self.session() as db:
            row = assessments.get(db, self.id, test_id)
            row.created_at, mode = self.clock.now, row.mode
            assessments.start(db, row)
        while True:
            with self.session() as db:
                row = assessments.get(db, self.id, test_id)
                if row.stage != Stage.in_progress:
                    break
                if mode == Mode.quiz:
                    view = assessments.next_item(db, row)
                    waiting = [view] if view else []
                else:
                    waiting = [v for v in assessments.items(db, row) if v.answer is None]
                for view in waiting:
                    q = view.question
                    seconds = self._seconds(q)
                    self.clock.forward(seconds)
                    text = self._answer(c, q, view.topic.name)
                    assessments.answer(db, row, view.item.id, text, int(seconds * 1000))
                if mode != Mode.quiz:
                    assessments.submit(db, row)
                db.commit()
        self.clock.forward(600)
        self.say_yes(c)

    @staticmethod
    def _seconds(question: Question) -> float:
        usual = assessments.MINUTES[question.type] * 60
        return usual * (0.45 + len(question.body) % 40 / 100)

    def _answer(self, c: Course, question: Question, topic: str) -> str:
        """Right answers come as often as the skill of the student says, so that the results are
        the same each time the data is loaded."""
        if question.rubric:
            return self.script.written(question.body).given
        start, end = c.topic(topic).skill
        day = (self.clock.now.astimezone(self.zone).date() - self.clock.today).days
        done = (day - c.diagnostic) / max(1, -c.diagnostic)
        skill = start + (end - start) * done
        if 0 < skill < 1:
            skill += EASIER[question.level]
        owed = self.owed[question.topic_id, "answers"] + skill
        right = owed >= 1
        self.owed[question.topic_id, "answers"] = owed - right
        key = question.answer_key[0]
        if right:
            return key
        if question.type == QuestionType.mcq:
            others = [str(i) for i in range(4) if str(i) != key]
            return others[len(question.body) % 3]
        if question.type == QuestionType.true_false:
            return "false" if key == "true" else "true"
        return next(q.wrong for t in c.topics for q in t.questions if q.body == question.body)

    # --- Plan, cards and questions -----------------------------------------------------------

    def ask_for_plan(self, c: Course) -> None:
        with self.session() as db:
            course = academics.get_course(db, self.id, self.courses[c.code])
            runs.start(db, course, GOAL)

    def say_yes(self, c: Course) -> None:
        """Approve what the agents propose for this course."""
        with self.session() as db:
            waiting = [
                (a.id, p.execution_id)
                for a, p in plans.pending(db, self.id)
                if p.course_id == self.courses[c.code]
            ]
        for approval_id, run_id in waiting:
            with self.session() as db:
                plans.decide(db, self.id, approval_id, True)
                db.commit()
                act_as(db, self.id)
                runs.after_decision(db, self.id, run_id)

    def morning(self) -> None:
        with self.session() as db:
            plans.daily_check(db, self.id)

    def study(self, c: Course) -> None:
        """Do the tasks of the day that no test has done already."""
        with self.session() as db:
            user = db.get_one(User, self.id)
            for task, course in plans.due_today(db, user):
                if course.id == self.courses[c.code] and task.activity != "mock":
                    self.clock.forward(task.minutes * 60)
                    plans.change_task(
                        db, task, db.get_one(StudyPlan, task.plan_id), TaskStatus.done, None
                    )

    def review_cards(self, c: Course, most: int) -> None:
        with self.session() as db:
            user = db.get_one(User, self.id)
            course = academics.get_course(db, self.id, self.courses[c.code])
            for card in cards.deck(db, user, course.id).today[:most]:
                self.clock.forward(20)
                owed = self.owed[course.id, "cards"] + 0.8
                self.owed[course.id, "cards"] = owed - (owed >= 1)
                cards.review(
                    db,
                    user,
                    course,
                    card.question.id if isinstance(card, cards.Mistake) else None,
                    card.source.topic_id if isinstance(card, cards.Note) else None,
                    card.source.chunk_id if isinstance(card, cards.Note) else None,
                    right=owed >= 1,
                )

    def chat(self, c: Course, number: int) -> None:
        talk = c.chats[number]
        with self.session() as db:
            row = assistant.start(db, self.id, self.courses[c.code], None, Depth(talk.depth))
            db.commit()
        for turn in talk.turns:
            self.clock.forward(90)
            with self.session() as db:
                assistant.ask(db, assistant.get(db, self.id, row.id), turn.ask)

    def assign(self, c: Course) -> None:
        """A drafted assignment. One answer is already changed by the student."""
        with self.session() as db:
            user = db.get_one(User, self.id)
            template = assignment_templates.add_starter(db, user, "assignment")
            details = {"reg_no": "SP24-BSE-000", "semester": "7", "section": "A"}
            assignment_templates.change(db, template, {"details": {**template.details, **details}})
        for sheet in c.assignments:
            with self.session() as db:
                user = db.get_one(User, self.id)
                course = academics.get_course(db, self.id, self.courses[c.code])
                values = {
                    "title": sheet.title,
                    "number": sheet.number,
                    "teacher": sheet.teacher,
                    "due_on": self.clock.today + timedelta(days=sheet.due_in),
                    "brief": sheet.sheet.strip(),
                }
                made = assignments.create(db, user, course, values).id
            with self.session() as db:
                row = assignments.get(db, self.id, made)
                written = {p.heading: p for p in assignments.parts(db, row)}
                if row.stage != "ready" or row.note:
                    raise SystemExit(f"The assignment was not drafted: {row.note}")
                for part in sheet.parts:
                    if part.edited:
                        written[part.heading].text = part.edited.strip()

    # --- The end -----------------------------------------------------------------------------

    def tidy(self) -> None:
        with self.session() as db:
            old = self.clock.now - SEEN_BEFORE
            db.execute(
                update(Notification)
                .where(Notification.user_id == self.id, Notification.created_at < old)
                .values(read_at=Notification.created_at + timedelta(hours=2))
            )
            # No AI model wrote these questions, so none is named.
            db.execute(
                update(Question).where(Question.user_id == self.id).values(llm_model="sample data")
            )


def play(student: Student, say: bool = True) -> None:
    clock, script = student.clock, student.script
    courses = prepared.courses()
    first = min(c.uploaded for c in courses)
    for day in range(first, 1):
        now = datetime.now(UTC)
        clock.set(day, 8)
        if day == 0 and clock.now > now - timedelta(hours=1):
            clock.now = now - timedelta(hours=1)  # the last steps must not lie in the future
        student.morning()
        if day in DAYS_OFF:
            continue
        for c in courses:
            script.use(c)
            if day == c.uploaded:
                clock.set(day, 10)
                student.upload(c)
                if say:
                    print(f"{c.title}: documents read")
            if day == c.mapped:
                clock.set(day, 11)
                student.build_map(c)
                student.write_questions(c)
            if day == c.diagnostic:
                clock.set(day, 17)
                student.take(c, student.prepare(c, Mode.diagnostic))
                if c.mock:  # made now, so that the quizzes leave its questions alone
                    exam = student.prepare(c, Mode.mock, minutes=c.mock[1])
                clock.forward(1800)
                student.ask_for_plan(c)
                if c is not courses[-1]:  # the last one waits, so that it can be shown
                    clock.forward(600)
                    student.say_yes(c)
            for at, count in c.quizzes:
                if at == day:
                    clock.set(day, 18)
                    student.take(c, student.prepare(c, Mode.quiz, count))
            if c.mock and c.mock[0] == day:
                clock.set(day, 15)
                student.take(c, exam)
            for number, talk in enumerate(c.chats):
                if talk.day == day:
                    clock.set(day, 19)
                    student.chat(c, number)
            if c.diagnostic < day < 0:
                clock.set(day, 20)
                student.study(c)
                if day % 2 == 0:
                    student.review_cards(c, 6)
    clock.back_to_now()
    for c in courses:  # tests that wait, and that need no AI to be taken
        script.use(c)
        student.prepare(c, Mode.quiz, c.ready_quiz)
        if c.ready_mock:
            script.reserved = True
            student.prepare(c, Mode.mock, minutes=c.ready_mock)
            script.reserved = False
        if c.assignments:
            student.assign(c)
        student.prepare_paper(c)
        if say:
            print(f"{c.title}: a month of work added")
    student.enter_marks()
    student.tidy()


def add_new_parts(user_id: uuid.UUID) -> list[str]:
    """Give a sample student of an earlier version what has been added since: marks, a practice
    lab exam, and an assignment. Nothing that is there already changes."""
    student = Student(Clock(demo.ZONE), Script())
    student.id = user_id
    with student.session() as db:
        no_marks = not marks.rules(db, user_id)
        no_assignment = db.scalar(select(Assignment.id).limit(1)) is None
        user = db.get_one(User, user_id)
        if user.institution == "Sample University":
            user.institution = INSTITUTION
        found = db.execute(select(CourseRow.code, CourseRow.id).where(CourseRow.user_id == user_id))
        student.courses = {code: course_id for code, course_id in found if code}
    if no_marks:
        student.enter_marks()
    with playing(student.script), _jobs_here():
        for c in prepared.courses():
            if c.code not in student.courses:
                continue
            student.script.use(c)
            if no_marks:
                student.prepare_paper(c)
            if no_assignment and c.assignments:
                student.assign(c)
    with student.session() as db:
        db.execute(
            update(Question)
            .where(Question.user_id == user_id, Question.created_at >= student.started)
            .values(llm_model="sample data")
        )
    return ["marks and a lab exam"] * no_marks + ["an assignment"] * no_assignment


# --- The command -------------------------------------------------------------------------


def find() -> uuid.UUID | None:
    with Session(get_engine()) as db:
        return db.scalar(select(User.id).where(User.email == demo.EMAIL))


def remove(user_id: uuid.UUID) -> None:
    with Session(get_engine(), expire_on_commit=False) as db:
        act_as(db, user_id)
        account.erase(db, db.get_one(User, user_id))


def count(user_id: uuid.UUID) -> dict[str, int]:
    """The rows of the demo student in each table."""
    found = {}
    with Session(get_engine()) as db:
        act_as(db, user_id)
        for mapper in Base.registry.mappers:
            if "user_id" in mapper.columns:
                table = mapper.class_
                query = select(func.count()).select_from(table).where(table.user_id == user_id)
                found[table.__tablename__] = db.scalar(query) or 0
    return dict(sorted(found.items()))


def _check_services() -> None:
    problem = "Start the whole app first, for example with: docker compose up --build"
    try:
        httpx.get(f"{get_settings().ml_url}/model", timeout=10).raise_for_status()
        get_redis().ping()
    except (httpx.HTTPError, redis.RedisError) as error:
        sys.exit(f"A part of the app does not answer ({type(error).__name__}). {problem}")


@contextmanager
def _jobs_here() -> Iterator[None]:
    """The jobs run here and now, and not in the worker, which has another clock."""
    inline = celery_app.conf.task_always_eager
    celery_app.conf.task_always_eager = True
    # The prepared questions do not fit every order, and that is no news for the person who loads.
    log = logging.getLogger("examready")
    level = log.level
    log.setLevel(logging.ERROR)
    try:
        yield
    finally:
        log.setLevel(level)
        celery_app.conf.task_always_eager = inline


def load(password: str, say: bool = True) -> uuid.UUID:
    clock, script = Clock(demo.ZONE), Script()
    student = Student(clock, script)
    try:
        with running(clock), playing(script), _jobs_here():
            clock.set(min(c.uploaded for c in prepared.courses()), 7)
            student.sign_up(password)
            play(student, say)
    except BaseException:
        if find() == student.id:
            remove(student.id)  # half a demo would only confuse
        raise
    return student.id


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m app.demo",
        description=demo.__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("command", choices=["load", "reset", "remove"])
    parser.add_argument("--password", help="needed if the app is open to the internet")
    given = parser.parse_args(arguments)
    password = given.password or demo.PASSWORD
    there = find()
    if given.command == "load" and there:
        if added := add_new_parts(there):
            sys.exit(f"{demo.EMAIL} was there already. Added {' and '.join(added)}.")
        sys.exit(f"{demo.EMAIL} exists already. Use reset to make it new.")
    if given.command != "remove":
        if get_settings().public_url.startswith("https") and not given.password:
            sys.exit("This app is public, so choose your own password with --password")
        if len(password) < 10:
            sys.exit("The password needs at least 10 characters")
        _check_services()
    if there and given.command in ("reset", "remove"):
        remove(there)
        print(f"Deleted {demo.EMAIL} and all its data")
    if given.command == "remove":
        return
    rows = count(load(password))
    print(f"\nAdded {sum(rows.values())} rows:")
    for table, number in rows.items():
        if number:
            print(f"  {number:5} {table}")
    print(f"\nLog in at {get_settings().public_url} with\n  {demo.EMAIL}\n  {password}")
