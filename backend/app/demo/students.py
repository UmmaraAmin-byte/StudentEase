"""A whole university of sample students, for showing the app with many users.

python -m app.demo.students load --count 500     adds those that are missing
python -m app.demo.students remove               deletes all of them

Names, marks and answers are invented, and every account is marked as a sample. The documents are
read, the topics mapped and the questions checked by the real code, once for each course, and then
copied for each student. The answers are marked by the real code too, and the estimates come from
the trained model. They log in with the password of the demo student.
"""

import argparse
import random
import sys
import uuid
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, insert, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import demo
from app.config import get_settings
from app.db import models as m
from app.db.session import act_as, get_engine
from app.demo import course as prepared
from app.demo import curriculum
from app.demo.clock import Clock, running
from app.demo.curriculum import Subject
from app.demo.load import EASIER, INSTITUTION, Student, _check_services, _jobs_here
from app.demo.script import Script, playing
from app.platform import security, storage
from app.services import academics, access, account, consents, marking, marks, mastery, readiness
from app.services import plans as study_plans
from app.services.passages import key

COUNT = 500
DOMAIN = "students.example.com"  # example.com belongs to nobody, so no email can reach a person
IDS = uuid.UUID("7c1f4f0e-6f0b-4b0e-9d59-3f1f6a9a5b11")
LOCK = 7_120_500
# How many of 100 students are in each semester. Classes get smaller over the years.
SHARES = (16, 15, 14, 13, 12, 11, 10, 9)
SEMESTER_DAYS = 182
LENGTH_DAYS = 130
GONE_DAYS = 100  # of the semester that runs now
KEYED = (m.QuestionType.mcq, m.QuestionType.true_false, m.QuestionType.blank)
SECONDS = {m.QuestionType.mcq: 55, m.QuestionType.true_false: 25, m.QuestionType.blank: 35}
# Parents first. Everything that the real code makes out of the documents of one course.
COPIED: tuple[type[m.Base], ...] = (
    m.UploadBatch, m.Material, m.Page, m.Chunk, m.CourseMap, m.Topic, m.TopicSource,
    m.TopicRelationship, m.TopicConflict, m.Question, m.Conversation, m.Message, m.Citation,
)  # fmt: skip
Row = dict[str, Any]


def id_of(number: int) -> uuid.UUID:
    return uuid.uuid5(IDS, str(number))


# --- One course, made by the real code ---------------------------------------------------


class _Template(Student):
    """Somebody who uploads the documents of one course and is deleted afterwards."""

    def enter(self, c: prepared.Course) -> None:
        with Session(get_engine()) as db:
            user = m.User(
                id=self.id,
                email=f"template-{self.id.hex}@{DOMAIN}",
                password_hash="-",  # noqa: S106 - nobody can log in with it
                full_name="Template",
                email_confirmed_at=self.clock.now,
            )
            access.accept_terms(user)
            db.add(user)
            db.commit()
        with self.session() as db:
            consents.update(db, self.id, {m.Purpose.course_llm: True})
            today = self.clock.today
            semester = m.Semester(
                user_id=self.id, name="-", starts_on=today, ends_on=today + timedelta(days=9)
            )
            academics.save_semester(db, semester, {})
            row = m.Course(user_id=self.id, semester_id=semester.id)
            self.courses[c.code] = academics.save_course(
                db, row, {"title": c.title, "code": c.code}
            ).id


@dataclass
class Template:
    course: prepared.Course
    course_id: uuid.UUID
    user_id: uuid.UUID
    made_at: datetime
    rows: dict[type[m.Base], list[Row]]
    files: dict[str, bytes]
    wrong: dict[str, str]  # for each gap to fill, a word that students mistake for the right one


def _make(c: prepared.Course, clock: Clock, script: Script) -> Template:
    maker = _Template(clock, script)
    clock.set(-1, 10)
    started = clock.now
    script.use(c)
    try:
        maker.enter(c)
        maker.upload(c)
        maker.build_map(c)
        maker.write_questions(c)
        for number in range(len(c.chats)):
            maker.chat(c, number)
        rows = {}
        with maker.session() as db:
            for model in COPIED:
                columns = [x for x in model.__table__.columns if x.computed is None]
                query = select(*columns).where(model.__table__.c.user_id == maker.id)
                rows[model] = [dict(r) for r in db.execute(query).mappings()]
        for question in rows[m.Question]:
            question["llm_model"] = "sample data"  # no AI wrote it
    finally:
        with Session(get_engine(), expire_on_commit=False) as db:
            act_as(db, maker.id)
            if user := db.get(m.User, maker.id):
                account.erase(db, user)
    wrong = {q.body: q.wrong for t in c.topics for q in t.questions if q.type == "blank"}
    return Template(
        c, maker.courses[c.code], maker.id, started, rows, dict(prepared.files(c)), wrong
    )


# --- One student -------------------------------------------------------------------------


class SampleStudent:
    """Everything of one student. The same number always gives the same student."""

    def __init__(self, number: int, clock: Clock, templates: dict[str, Template]) -> None:
        self.number, self.clock, self.templates = number, clock, templates
        self.id = id_of(number)
        self.random = random.Random(f"student {number}")  # noqa: S311 - no secret
        self.ability = max(-2.0, min(2.0, self.random.gauss(0.1, 0.85)))
        self.programme = self.random.choice(list(curriculum.PROGRAMMES))
        self.semester = self.random.choices(range(1, 9), SHARES)[0]
        self.zone = ZoneInfo(demo.ZONE)
        self.rows: dict[type[m.Base], list[Row]] = defaultdict(list)
        self.files: list[tuple[str, bytes]] = []
        self.graded: list[tuple[int, float]] = []  # credit hours and grade points
        self.scores: list[float] = []
        self.planned: list[tuple[uuid.UUID, int]] = []
        self.starts = clock.today - timedelta(days=GONE_DAYS)

    def at(self, day: date, hour: int, minute: int = 0) -> datetime:
        return datetime.combine(day, time(hour, minute), self.zone)

    def day(self, offset: int) -> date:
        return self.clock.today + timedelta(days=offset)

    def add(self, model: type[m.Base], **values: Any) -> uuid.UUID:
        row = {"id": uuid.uuid4(), "user_id": self.id, **values}
        self.rows[model].append(row)
        return row["id"]

    @property
    def registration(self) -> str:
        """The term in which they started, the programme, and a number."""
        first = self.starts - timedelta(days=SEMESTER_DAYS * (self.semester - 1))
        term = "FA" if first.month >= 7 else "SP"
        return f"{term}{first:%y}-{self.programme}-{self.number:03}"

    def user(self, password_hash: str) -> Row:
        name = curriculum.name(self.number)
        joined = self.at(self.day(-self.random.randint(45, GONE_DAYS)), self.random.randint(9, 21))
        return {
            "id": self.id,
            "email": f"{name.lower().replace(' ', '.')}.{self.number:03}@{DOMAIN}",
            "password_hash": password_hash,
            "full_name": name,
            "institution": INSTITUTION,
            "programme": f"{curriculum.PROGRAMMES[self.programme]}, semester {self.semester}",
            "daily_minutes": self.random.choice((60, 90, 120, 120, 150, 180)),
            "time_zone": demo.ZONE,
            "role": m.Role.student,
            "email_confirmed_at": joined,
            "terms_version": access.TERMS_VERSION,
            "terms_accepted_at": joined,
            "paid_until": self.clock.now + timedelta(days=365),
            "created_at": joined,
        }

    # --- Semesters, courses and marks ------------------------------------------------------

    def study(self) -> None:
        self.add(m.Consent, purpose=m.Purpose.course_llm, free_key=True)
        rules = {k: v for k, v in marks.COMSATS.items()}
        goal = min(3.9, max(2.5, round(2.95 + 0.4 * self.ability, 1)))
        self.add(
            m.GradingRules,
            **rules,
            earlier=[],
            degree_credits=curriculum.credits(self.programme),
            target_cgpa=goal,
        )
        for number in range(1, self.semester + 1):
            back = self.semester - number
            starts = self.starts - timedelta(days=SEMESTER_DAYS * back)
            ends = starts + timedelta(days=LENGTH_DAYS)
            semester = self.add(
                m.Semester, name=f"Semester {number}", starts_on=starts, ends_on=ends
            )
            for place, subject in enumerate(curriculum.subjects(self.programme, number)):
                if back:
                    self._finished(semester, subject, ends - timedelta(days=12 - 2 * place))
                else:
                    self._running(semester, subject, self.day(14 + 3 * place))

    def _course(self, semester: uuid.UUID, subject: Subject, exam: date, target: int) -> uuid.UUID:
        return self.add(
            m.Course,
            semester_id=semester,
            title=subject.title,
            code=subject.code,
            exam_at=self.at(exam, self.random.choice((9, 11, 14))),
            exam_format=m.ExamFormat.practical if not subject.theory else m.ExamFormat.mixed,
            target_grade=target,
        )

    def _mark(self, level: float, out_of: float, spread: float = 9) -> float:
        percent = max(15.0, min(100.0, self.random.gauss(level, spread)))
        return round(2 * out_of * percent / 100) / 2

    def _marks(self, course: uuid.UUID, subject: Subject, level: float, done: bool) -> list[Row]:
        """The marks by the rules of COMSATS: all of them, or those of the first 14 weeks."""
        both = subject.theory > 0 and subject.lab > 0
        parts = [
            p
            for p in deepcopy(marks.COMSATS["parts"])
            if (subject.lab if p["kind"].startswith("lab_") else subject.theory)
        ]
        for part in parts:
            kind = part["kind"].removeprefix("lab_")
            given = len(part["marks"])
            if not done:
                given = {"final": 0, "midterm": 1}.get(kind, self.random.choice((3, 3, 4)))
            for mark in part["marks"][:given]:
                easier = 6 if kind == "assignment" or part["kind"].startswith("lab_") else 0
                mark["got"] = self._mark(level + easier, mark["out_of"])
        share = 100 * subject.lab / (subject.theory + subject.lab) if both else 0
        share = share if subject.theory else 100
        total, halves = total_of(parts, share)
        bands = marks.COMSATS["bands"]
        found = next(b for b in bands if int(total + 0.5) >= b["lowest"])
        if any(int(half + 0.5) < 50 for half in halves):
            found = bands[-1]
        credits = subject.theory + subject.lab
        if done:
            self.graded.append((credits, found["points"]))
        aim = max(0, min(8, round(3 - 2 * self.ability + self.random.choice((-1, 0, 0)))))
        self.add(
            m.CourseMarks,
            course_id=course,
            theory_credits=subject.theory,
            lab_credits=subject.lab,
            lab_share=share,
            parts=parts,
            target=None if done else bands[aim]["letter"],
            final_grade=found["letter"] if done else None,
        )
        return parts

    def _finished(self, semester: uuid.UUID, subject: Subject, exam: date) -> None:
        course = self._course(semester, subject, exam, 75)
        self._marks(course, subject, 72 + 9 * self.ability + self.random.gauss(0, 5), done=True)

    def _running(self, semester: uuid.UUID, subject: Subject, exam: date) -> None:
        target = max(55, min(95, round(75 + 8 * self.ability)))
        course = self._course(semester, subject, exam, target)
        self._marks(course, subject, 70 + 9 * self.ability + self.random.gauss(0, 5), done=False)
        if template := self.templates.get(subject.code):
            self._work(course, template)
            return
        for position, name in enumerate(subject.topics):  # added by hand
            self.add(
                m.Topic,
                course_id=course,
                name=name,
                found_as=key(name),
                position=position + 1,
                in_syllabus=True,
                edited=True,
                removed=False,
            )

    # --- Documents, topics, questions and tests ----------------------------------------------

    def _work(self, course: uuid.UUID, template: Template) -> None:
        first = -self.random.randint(14, 40)  # the day of the upload
        begins = self.at(self.day(first), self.random.randint(9, 20), self.random.randint(0, 59))
        made = self._copy(course, template, begins - template.made_at)
        tests = self.random.choice((1, 2, 3, 3, 3, 4, 4, 4))
        days = [first + 1] + sorted(self.random.sample(range(first + 2, 0), tests))
        self._tests(course, template, made, days)

    def _copy(
        self, course: uuid.UUID, template: Template, later: timedelta
    ) -> dict[type[m.Base], list[Row]]:
        new = {template.user_id: self.id, template.course_id: course}
        for rows in template.rows.values():
            new |= {r["id"]: uuid.uuid4() for r in rows}
        new |= {r["version"]: uuid.uuid4() for r in template.rows[m.Material]}

        def moved(value: Any) -> Any:
            if isinstance(value, uuid.UUID):
                return new.get(value, value)
            return value + later if isinstance(value, datetime) else value

        made = {
            model: [{k: moved(v) for k, v in r.items()} for r in rows]
            for model, rows in template.rows.items()
        }
        for model, rows in made.items():
            self.rows[model] += rows
        for r in made[m.Material]:
            prefix = f"{self.id}/{course}/{r['id']}/{r['version']}/"
            self.files.append((f"{prefix}original", template.files[r["name"]]))
        return made

    def _tests(
        self,
        course: uuid.UUID,
        template: Template,
        made: dict[type[m.Base], list[Row]],
        days: list[int],
    ) -> None:
        topics = {r["id"]: m.Topic(**r) for r in made[m.Topic]}
        skills = {
            t: sum(template.course.topic(row.name).skill) / 2 + 0.13 * self.ability
            + self.random.gauss(0, 0.1)
            for t, row in topics.items()
        }  # fmt: skip
        left = [m.Question(**r) for r in made[m.Question] if r["type"] in KEYED]
        self.random.shuffle(left)
        found: list[mastery.Result] = []
        # Most of the exam lies in a few topics, and a student practises those first.
        largest: list[uuid.UUID] = []
        for t in sorted(topics, key=lambda t: -(topics[t].exam_weight or 0)):
            if sum(topics[x].exam_weight or 0 for x in largest) < 60:
                largest.append(t)
        for number, day in enumerate(days):
            if number == 0:
                mode, types = m.Mode.diagnostic, [m.QuestionType.mcq]
                asked = [q for q in left if q.type == m.QuestionType.mcq]
                chosen = [q for t in topics for q in [x for x in asked if x.topic_id == t][:1]]
            else:
                mode, types = m.Mode.quiz, list(KEYED)
                # Of those, the ones with the fewest answers first, as a quiz does it.
                seen = {t: sum(r.question.topic_id == t for r in found) for t in topics}
                left.sort(key=lambda q: (q.topic_id not in largest, seen[q.topic_id] // 2))
                chosen = left[: self.random.randint(5, 8)]
            if len(left) - len(chosen) < 5:
                break
            left = [q for q in left if q not in chosen]
            grown = 0.16 * (number / len(days) - 0.5)
            found += self._take(
                course, mode, types, chosen, list(topics), day,
                lambda q, up=grown: skills[q.topic_id] + up + EASIER[q.level],  # type: ignore[misc]
                template.wrong,
            )  # fmt: skip
            self._estimate(course, topics, found)
        # A quiz that waits, so that one can be taken without the AI.
        self._test(course, m.Mode.quiz, list(KEYED), list(topics), 5, stage=m.Stage.ready,
                   at=self.at(self.day(-1), 21))  # fmt: skip
        if self.random.random() < 0.92:
            self.planned.append((course, max(days[0] + 1, -self.random.randint(3, 9))))

    def _test(
        self,
        course: uuid.UUID,
        mode: m.Mode,
        types: list[m.QuestionType],
        topics: list[uuid.UUID],
        count: int,
        stage: m.Stage,
        at: datetime,
        started: datetime | None = None,
    ) -> uuid.UUID:
        return self.add(
            m.Assessment,
            course_id=course,
            mode=mode,
            stage=stage,
            stage_at=at,
            level=m.Level.medium if mode == m.Mode.diagnostic else None,
            types=[str(t) for t in types],
            topic_ids=[str(t) for t in topics],
            question_count=count,
            started_at=started,
            submitted_at=at if started else None,
            created_at=(started or at) - timedelta(minutes=2),
        )

    def _take(
        self,
        course: uuid.UUID,
        mode: m.Mode,
        types: list[m.QuestionType],
        chosen: list[m.Question],
        topics: list[uuid.UUID],
        day: int,
        skill: Callable[[m.Question], float],
        wrong: dict[str, str],
    ) -> list[mastery.Result]:
        started = self.at(self.day(day), self.random.randint(15, 21), self.random.randint(0, 59))
        clock, results, items, answers = started, [], [], []
        test_id = uuid.uuid4()
        for position, q in enumerate(chosen, 1):
            item_id = uuid.uuid4()
            seconds = SECONDS[q.type] * self.random.uniform(0.5, 1.6)
            clock += timedelta(seconds=seconds + 4)
            right = self.random.random() < min(0.97, max(0.06, skill(q)))
            answer = m.Answer(
                id=uuid.uuid4(),
                user_id=self.id,
                item_id=item_id,
                text=q.answer_key[0] if right else self._mistake(q, wrong),
                answered_at=clock,
                response_ms=int(seconds * 1000),
                points=[],
                created_at=clock,
            )
            marking.mark_by_key(q, answer)
            items.append(
                {
                    "id": item_id,
                    "user_id": self.id,
                    "assessment_id": test_id,
                    "question_id": q.id,
                    "position": position,
                    "created_at": clock,
                }
            )
            answers.append(_values(answer))
            judged = mastery.judge(q, answer)
            if judged is not None:
                results.append(mastery.Result(q, answer, judged, test_id))
        made = self._test(
            course, mode, types, topics, len(chosen), m.Stage.finished, clock, started
        )
        row = next(r for r in self.rows[m.Assessment] if r["id"] == made)
        row["id"] = test_id
        self.rows[m.AssessmentItem] += items
        self.rows[m.Answer] += answers
        return results

    def _mistake(self, q: m.Question, wrong: dict[str, str]) -> str:
        if self.random.random() < 0.12:
            return ""  # "I don't know"
        if q.type == m.QuestionType.mcq:
            return self.random.choice([str(i) for i in range(4) if str(i) != q.answer_key[0]])
        if q.type == m.QuestionType.true_false:
            return "false" if q.answer_key[0] == "true" else "true"
        return wrong[q.body]

    def _estimate(
        self, course: uuid.UUID, topics: dict[uuid.UUID, m.Topic], found: list[mastery.Result]
    ) -> None:
        """What the app does after each test, with the same model and the same formula."""
        if not found:
            return
        at = found[-1].answer.answered_at + timedelta(seconds=5)
        with Session(get_engine()) as db:
            model, predicted = mastery.predict(db, found, list(topics), at)
            model_id = mastery._register(db, model)
            db.commit()
        before = {r["topic_id"]: r["answers_used"] for r in self.rows[m.Mastery]}
        now: list[Row] = []
        for p in predicted:
            row: Row = {
                "topic_id": p.topic,
                "probability": p.probability,
                "low": p.low,
                "high": p.high,
                "answers_used": p.answers,
                "model_id": model_id,
                "predicted_at": at,
                "created_at": at,
            }
            now.append(row)
            if p.answers and before.get(p.topic) != p.answers:
                self.add(m.MasteryHistory, **row)
        kept = [r for r in self.rows[m.Mastery] if r["topic_id"] not in topics]
        self.rows[m.Mastery] = kept
        for row in now:
            self.add(m.Mastery, **row)
        report = readiness.calculate(
            [mastery.View(topics[r["topic_id"]], m.Mastery(**r)) for r in now]
        )
        if report:
            self.add(
                m.Readiness,
                course_id=course,
                score=report.score,
                low=report.low,
                high=report.high,
                coverage=report.coverage,
                formula_version=readiness.FORMULA,
                created_at=at,
            )

    # --- Saving --------------------------------------------------------------------------

    def summary(self) -> Row:
        last = {r["course_id"]: r["score"] for r in self.rows[m.Readiness]}
        scores = [s for s in last.values() if s is not None]
        credits = sum(c for c, _ in self.graded)
        return {
            "student_id": self.id,
            "number": self.number,
            "registration": self.registration,
            "programme": curriculum.PROGRAMMES[self.programme],
            "semester": self.semester,
            "courses": len(self.rows[m.Course]),
            "answers": len(self.rows[m.Answer]),
            "cgpa": sum(c * p for c, p in self.graded) / credits if credits else None,
            "readiness": sum(scores) / len(scores) if scores else None,
        }

    def save(self, password_hash: str) -> None:
        user = self.user(password_hash)
        self.study()
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda f: storage.put(f[0], f[1], "application/pdf"), self.files))
        with Session(get_engine(), expire_on_commit=False) as db:
            act_as(db, self.id)
            db.execute(insert(m.User), [user])
            for table in m.Base.metadata.sorted_tables:
                model = _MODELS.get(table.name)
                if model and self.rows.get(model):
                    rows = self.rows[model]
                    names = {n for r in rows for n in r}
                    everywhere = [{"created_at": user["created_at"]} | r for r in rows]
                    db.execute(
                        insert(table),
                        [{n: r.get(n) for n in names | {"created_at"}} for r in everywhere],
                    )
            db.execute(insert(m.SampleStudent), [self.summary()])
            db.flush()
            self._plan(db)
            db.commit()

    def _plan(self, db: Session) -> None:
        """Plans that started some days ago, by the real planner."""
        for course, day in self.planned:
            self.clock.set(day, 20)
            try:
                plan = study_plans.make_draft(db, self.id, course, "Your first plan")
            except study_plans.CannotPlan:
                continue
            approval = study_plans.ask_approval(db, plan)
            study_plans.decide(db, self.id, approval.id, True)
            for task in study_plans.tasks_of(db, plan):
                if task.due_on < self.clock.today and self.random.random() < 0.85:
                    task.status = m.TaskStatus.done
                    task.done_at = self.at(task.due_on, self.random.randint(17, 22))
            db.flush()
            db.execute(
                update(m.Notification)
                .where(m.Notification.user_id == self.id, m.Notification.read_at.is_(None))
                .values(created_at=self.clock.now, read_at=self.clock.now + timedelta(minutes=5))
            )
        self.clock.back_to_now()
        study_plans.daily_check(db, self.id)


_MODELS: dict[str, type[m.Base]] = {
    mapper.class_.__tablename__: mapper.class_ for mapper in m.Base.registry.mappers
}


def _values(row: m.Base) -> Row:
    return {c.key: getattr(row, c.key) for c in row.__table__.columns}


def total_of(parts: list[Row], lab_share: float) -> tuple[float, list[float]]:
    """Out of 100, and the theory and the lab by themselves, as in frontend/…/marks/grades.ts."""
    halves, total = [], 0.0
    for lab, share in ((False, 100 - lab_share), (True, lab_share)):
        mine = [p for p in parts if p["kind"].startswith("lab_") == lab]
        if not mine or not share:
            continue
        half = sum(
            p["weight"] * (x["got"] or 0) / x["out_of"] / len(p["marks"])
            for p in mine
            for x in p["marks"]
        )
        halves.append(half)
        total += share * half / 100
    return total, halves if len(halves) == 2 else []


# --- The command -------------------------------------------------------------------------


def there() -> set[int]:
    with Session(get_engine()) as db:
        return set(db.scalars(select(m.SampleStudent.number)))


def _erase(student_id: uuid.UUID) -> None:
    with Session(get_engine(), expire_on_commit=False) as db:
        act_as(db, student_id)
        if user := db.get(m.User, student_id):
            account.erase(db, user)


def _alone(engine: Engine) -> Any:
    """A lock that ends with this process. Two of them at once would only disturb each other."""
    connection = engine.connect().execution_options(isolation_level="AUTOCOMMIT")
    connection.detach()  # closing it then really ends it, and the lock with it
    if not connection.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": LOCK}):
        connection.close()
        sys.exit("The sample students are being changed already")
    return connection


def load(count: int, password: str, say: bool = True) -> int:
    """Each student is saved as a whole, so a load that was cut off simply goes on."""
    missing = sorted(set(range(1, count + 1)) - there())
    if not missing:
        return 0
    clock, script = Clock(demo.ZONE), Script()
    added, password_hash = 0, security.hash_password(password)
    with running(clock), playing(script), _jobs_here():
        templates = {}
        for c in prepared.class_courses():
            templates[c.code] = _make(c, clock, script)
            if say:
                print(f"Course ready: {c.title}", flush=True)
        clock.back_to_now()
        for number in missing:
            try:
                SampleStudent(number, clock, templates).save(password_hash)
                added += 1
            except IntegrityError:
                # Somebody registered with this address. Their account stays as it is.
                storage.delete_student(id_of(number))
            except BaseException:
                storage.delete_student(id_of(number))
                raise
            if say and number % 50 == 0:
                print(f"{number} of {count} students", flush=True)
    return added


def remove() -> int:
    with Session(get_engine()) as db:
        found = list(db.scalars(select(m.SampleStudent.student_id)))
    with _jobs_here(), ThreadPoolExecutor(4) as pool:
        list(pool.map(_erase, found))
    return len(found)


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m app.demo.students",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("command", choices=["load", "remove"])
    parser.add_argument("--count", type=int, default=COUNT, choices=range(1, 1001), metavar="N")
    parser.add_argument("--password", help="needed if the app is open to the internet")
    given = parser.parse_args(arguments)
    lock = _alone(get_engine())
    try:
        if given.command == "remove":
            print(f"Deleted {remove()} sample students and all their data")
            return
        if get_settings().public_url.startswith("https") and not given.password:
            sys.exit("This app is public, so choose your own password with --password")
        password = given.password or demo.PASSWORD
        if len(password) < 10:
            sys.exit("The password needs at least 10 characters")
        _check_services()
        print(f"Added {load(given.count, password)} sample students")
    finally:
        lock.close()


if __name__ == "__main__":
    main()
