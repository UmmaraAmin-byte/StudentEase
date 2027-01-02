"""Study plans: making a draft, asking for approval, and what happens to each task."""

import uuid
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import (
    Activity,
    Approval,
    ApprovalStatus,
    Assessment,
    Course,
    LinkStatus,
    Mode,
    NoticeType,
    Paper,
    PlanStatus,
    SampleStudent,
    StudyPlan,
    StudyTask,
    TaskStatus,
    Topic,
    TopicRelationship,
    TopicSource,
    User,
)
from app.errors import AppError, NotFound
from app.services import documents, mastery, notices, planning
from app.services.documents import Hit
from app.services.planning import Fact, Task

LARGE_SHARE = 0.25
MASTERY_MOVED = 0.10
TOP = 5
WORTH_SAYING = 0.03  # with many topics, each one is a tiny part of the exam
APPROVAL_TIME = timedelta(days=7)
PROOF = 3  # answers on a topic that show it was practised


class CannotPlan(Exception):
    """The message is for the student."""


# --- Facts -----------------------------------------------------------------------------


def local(user: User, at: datetime | None = None) -> date:
    """A day in the student's own time zone."""
    return (at or datetime.now(UTC)).astimezone(ZoneInfo(user.time_zone)).date()


@dataclass
class Situation:
    user: User
    course: Course
    today: date
    exam: date
    goal: float
    facts: list[Fact]
    links: list[tuple[uuid.UUID, uuid.UUID]]
    right: dict[uuid.UUID, int]

    @property
    def ranking(self) -> dict[uuid.UUID, float]:
        return planning.priorities(self.facts, self.links, self.goal)


def look(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> Situation:
    """Everything a plan is made from. Raises CannotPlan if something needed is missing."""
    user = db.get(User, user_id)
    course = db.scalar(select(Course).where(Course.id == course_id, Course.user_id == user_id))
    if user is None or course is None:
        raise CannotPlan("The course does not exist any more")
    if course.exam_at is None:
        raise CannotPlan("The course has no exam date yet. Set it with “Edit course”.")
    today, exam = local(user), local(user, course.exam_at)
    if exam <= today:
        raise CannotPlan("There is no full day left before the exam")
    facts = read_facts(db, user_id, course_id)
    if not facts:
        raise CannotPlan("The course has no topics yet. Build the topic map first.")
    ids = [f.id for f in facts]
    links = db.execute(
        select(TopicRelationship.from_topic, TopicRelationship.to_topic).where(
            TopicRelationship.user_id == user_id,
            TopicRelationship.from_topic.in_(ids),
            TopicRelationship.status != LinkStatus.rejected,
        )
    ).all()
    right = Counter(r.question.topic_id for r in mastery.results(db, user_id, course_id) if r.right)
    goal = float(course.target_grade) / 100 if course.target_grade else planning.DEFAULT_GOAL
    return Situation(
        user, course, today, exam, goal, facts, [(a, b) for a, b in links], dict(right)
    )


def read_facts(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> list[Fact]:
    views = mastery.read(db, user_id, course_id)
    with_material = set(
        db.scalars(select(TopicSource.topic_id).where(TopicSource.user_id == user_id))
    )
    return [
        Fact(
            id=v.topic.id,
            name=v.topic.name,
            parent=v.topic.parent_id,
            share=v.topic.exam_weight,
            mastery=v.now.probability if v.now else None,
            answers=v.now.answers_used if v.now else 0,
            has_material=v.topic.id in with_material,
        )
        for v in views
    ]


def free_minutes(db: Session, now: Situation) -> dict[date, int]:
    """The daily minutes, less the work for other courses and what was done today."""
    rows = db.execute(
        select(StudyTask.due_on, func.sum(StudyTask.minutes))
        .join(StudyPlan, StudyPlan.id == StudyTask.plan_id)
        .where(
            StudyTask.user_id == now.user.id,
            StudyTask.due_on >= now.today,
            StudyPlan.status == PlanStatus.active,
            StudyTask.status != TaskStatus.skipped,
            (StudyPlan.course_id != now.course.id) | (StudyTask.status == TaskStatus.done),
        )
        .group_by(StudyTask.due_on)
    )
    used = {day: int(minutes) for day, minutes in rows}
    days = (now.today + timedelta(days=i) for i in range((now.exam - now.today).days))
    return {d: max(0, now.user.daily_minutes - used.get(d, 0)) for d in days}


# --- Plans -----------------------------------------------------------------------------


def current(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> StudyPlan | None:
    return db.scalar(
        select(StudyPlan).where(
            StudyPlan.user_id == user_id,
            StudyPlan.course_id == course_id,
            StudyPlan.status == PlanStatus.active,
        )
    )


def tasks_of(db: Session, plan: StudyPlan | None) -> list[StudyTask]:
    if plan is None:
        return []
    return list(
        db.scalars(
            select(StudyTask)
            .where(StudyTask.plan_id == plan.id, StudyTask.user_id == plan.user_id)
            .order_by(StudyTask.due_on, StudyTask.created_at, StudyTask.id)
        )
    )


def _as_task(row: StudyTask) -> Task:
    return Task(row.topic_id, row.activity, row.due_on, row.minutes, row.interval_days)


def learned(rows: Sequence[StudyTask], user: User) -> dict[uuid.UUID, date]:
    """Topics with every learning session done, and the day of the last one."""
    found: dict[uuid.UUID, date] = {}
    still_open: set[uuid.UUID] = set()
    for t in rows:
        if t.topic_id is None or t.activity not in (Activity.read, Activity.practice):
            continue
        if t.status == TaskStatus.done and t.done_at:
            day = local(user, t.done_at)
            found[t.topic_id] = max(day, found.get(t.topic_id, day))
        elif t.status == TaskStatus.todo:
            still_open.add(t.topic_id)
    return {t: day for t, day in found.items() if t not in still_open}


def evidence(now: Situation, fact: Fact, share: float) -> str:
    """The facts behind a task, in words. Written by code, so it is always true."""
    parts = []
    if fact.answers:
        got = now.right.get(fact.id, 0)
        parts.append(f"You got {got} of {fact.answers} answers right")
        if fact.mastery is not None and fact.answers >= mastery.ENOUGH:
            parts.append(
                f"Your estimate is {fact.mastery * 100:.0f}% and your goal {now.goal * 100:.0f}%"
            )
    else:
        parts.append("You have not answered a question on it yet")
    if share >= WORTH_SAYING:
        parts.append(f"It is about {share * 100:.0f}% of the exam")
    if any(a == fact.id for a, _ in now.links):
        parts.append("Other topics build on it")
    if not fact.has_material:
        parts.append("Your documents do not cover it")
    return ". ".join(parts) + "."


def make_draft(
    db: Session,
    user_id: uuid.UUID,
    course_id: uuid.UUID,
    reason: str,
    run_id: uuid.UUID | None = None,
    advice: Mapping[uuid.UUID, tuple[Activity, str]] | None = None,
) -> StudyPlan:
    """A new version of the plan. It has no effect until it is activated."""
    # One draft at a time for each course.
    db.scalar(select(Course.id).where(Course.id == course_id).with_for_update(key_share=True))
    now, advice = look(db, user_id, course_id), advice or {}
    old = current(db, user_id, course_id)
    old_tasks = tasks_of(db, old)
    schedule = planning.build(
        now.today,
        now.exam,
        free_minutes(db, now),
        now.facts,
        now.links,
        now.goal,
        {t: activity for t, (activity, _) in advice.items()},
        learned(old_tasks, now.user),
    )
    if not schedule.tasks:
        raise CannotPlan("There is no free study time before the exam")
    _drop_drafts(db, user_id, course_id)
    last = db.scalar(select(func.max(StudyPlan.version)).where(StudyPlan.course_id == course_id))
    names = {f.id: f.name for f in now.facts}
    plan = StudyPlan(
        user_id=user_id,
        course_id=course_id,
        version=(last or 0) + 1,
        status=PlanStatus.draft,
        reason=reason[:300],
        execution_id=run_id,
        exam_on=now.exam,
        daily_minutes=now.user.daily_minutes,
        goal=now.goal,
        mastery={str(f.id): f.mastery for f in now.facts},
        ranking=[str(t) for t in now.ranking],
        left_out=[names[t] for t in schedule.left_out],
    )
    remaining = [_as_task(t) for t in old_tasks if t.status == TaskStatus.todo]
    plan.large_because = _why_large(db, now, old, remaining, schedule)
    db.add(plan)
    db.flush()
    share = planning.shares(now.facts)
    facts = {f.id: f for f in now.facts}
    for t in schedule.tasks:
        text = "A rehearsal of the whole exam, while there is still time to close gaps."
        if t.topic:
            text = evidence(now, facts[t.topic], share[t.topic])
        activity, words = advice.get(t.topic, (None, "")) if t.topic else (None, "")
        db.add(
            StudyTask(
                user_id=user_id,
                plan_id=plan.id,
                topic_id=t.topic,
                activity=t.activity,
                due_on=t.due,
                minutes=t.minutes,
                status=TaskStatus.todo,
                evidence=text[:300],
                advice=(words[:300] or None) if t.activity == activity else None,
                interval_days=t.interval,
            )
        )
    db.flush()
    return plan


def _why_large(
    db: Session,
    now: Situation,
    old: StudyPlan | None,
    remaining: list[Task],
    schedule: planning.Schedule,
) -> list[str]:
    why = []
    if old is None:
        why.append("It is your first plan for this course")
    elif (part := planning.share_changed(remaining, schedule.tasks)) > LARGE_SHARE:
        why.append(f"It changes {min(part, 1) * 100:.0f}% of the tasks that are left")
    syllabus = {
        t.id: t.name
        for t in db.scalars(
            select(Topic).where(Topic.course_id == now.course.id, Topic.in_syllabus)
        )
    }
    dropped = [syllabus[t] for t in schedule.left_out if t in syllabus]
    if dropped:
        shown = ", ".join(dropped[:3]) + (f" and {len(dropped) - 3} more" if dropped[3:] else "")
        why.append(f"There is no time for {shown}")
    if old and (old.exam_on != now.exam or old.goal != now.goal):
        why.append("The exam date or your target grade changed")
    if old and old.daily_minutes < now.user.daily_minutes:
        why.append("Your daily study time changed")
    return why


def _drop_drafts(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> None:
    drafts = db.scalars(
        select(StudyPlan).where(
            StudyPlan.user_id == user_id,
            StudyPlan.course_id == course_id,
            StudyPlan.status == PlanStatus.draft,
        )
    )
    for plan in drafts:
        close_draft(db, plan)


def close_draft(db: Session, plan: StudyPlan) -> None:
    plan.status = PlanStatus.declined
    approval = approval_of(db, plan)
    if approval and approval.status == ApprovalStatus.pending:
        approval.status = ApprovalStatus.expired


def activate(db: Session, plan: StudyPlan) -> None:
    """The only way a plan becomes active. A large change needs the student's yes."""
    if plan.status == PlanStatus.active:
        return
    if plan.status != PlanStatus.draft:
        raise AppError(409, "plan_closed", "This plan was already declined or replaced")
    if plan.large_because:
        approval = approval_of(db, plan)
        if approval is None or approval.status != ApprovalStatus.approved:
            raise AppError(409, "approval_needed", "The student has not approved this plan")
    old = current(db, plan.user_id, plan.course_id)
    if old:
        old.status = PlanStatus.replaced
        db.flush()  # a course has one active plan at a time
    plan.status, plan.activated_at = PlanStatus.active, datetime.now(UTC)
    db.flush()


def _before(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> StudyPlan | None:
    return db.scalar(
        select(StudyPlan)
        .where(
            StudyPlan.user_id == user_id,
            StudyPlan.course_id == course_id,
            StudyPlan.status == PlanStatus.replaced,
        )
        .order_by(StudyPlan.activated_at.desc())
        .limit(1)
    )


def can_undo(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> bool:
    plan, before = current(db, user_id, course_id), _before(db, user_id, course_id)
    if plan is None or before is None:
        return False
    return all(t.status != TaskStatus.done for t in tasks_of(db, plan))


def undo(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> StudyPlan:
    """Go back to the plan before. Refused once work was done on the new one."""
    plan, before = current(db, user_id, course_id), _before(db, user_id, course_id)
    if plan is None or before is None:
        raise AppError(409, "nothing_to_undo", "There is no earlier plan")
    if not can_undo(db, user_id, course_id):
        raise AppError(409, "work_done", "You already finished tasks of this plan")
    plan.status = PlanStatus.declined
    db.flush()
    before.status = PlanStatus.active
    db.flush()
    return before


def restart_revision(
    db: Session, plan: StudyPlan, topic_ids: Sequence[uuid.UUID]
) -> list[StudyTask]:
    """Revise these topics again from tomorrow, in the free time that the plan leaves.

    The revisions they still had are replaced. This stays a small change: at most four short
    tasks for each topic, and nothing else moves.
    """
    now = look(db, plan.user_id, plan.course_id)
    rows = tasks_of(db, plan)
    old = [
        t
        for t in rows
        if t.topic_id in topic_ids and t.activity == Activity.revise and t.status == TaskStatus.todo
    ]
    free = free_minutes(db, now)
    for t in rows:
        if t.status == TaskStatus.todo and t not in old and t.due_on in free:
            free[t.due_on] -= t.minutes
    facts = {f.id: f for f in now.facts}
    share = planning.shares(now.facts)
    length = planning.MINUTES[Activity.revise]
    added = []
    for topic in topic_ids:
        taken: set[date] = set()
        for day, interval in planning.revision_days(now.today, now.exam):
            on = next((d for d, minutes in free.items() if d >= day and minutes >= length), None)
            if on is None or on in taken:
                continue
            taken.add(on)
            free[on] -= length
            added.append(
                StudyTask(
                    user_id=plan.user_id,
                    plan_id=plan.id,
                    topic_id=topic,
                    activity=Activity.revise,
                    due_on=on,
                    minutes=length,
                    status=TaskStatus.todo,
                    evidence=evidence(now, facts[topic], share.get(topic, 0)),
                    interval_days=interval,
                )
            )
    if added:
        for t in old:
            db.delete(t)
        db.add_all(added)
        db.flush()
    return added


def is_outdated(plan: StudyPlan, now: Situation) -> bool:
    return (
        plan.exam_on != now.exam
        or plan.goal != now.goal
        or plan.daily_minutes != now.user.daily_minutes
        or changed(plan, now.facts, list(now.ranking))
    )


def due_today(db: Session, user: User) -> list[tuple[StudyTask, Course]]:
    rows = db.execute(
        select(StudyTask, Course)
        .join(StudyPlan, StudyPlan.id == StudyTask.plan_id)
        .join(Course, Course.id == StudyPlan.course_id)
        .where(
            StudyTask.user_id == user.id,
            StudyPlan.status == PlanStatus.active,
            StudyTask.status == TaskStatus.todo,
            StudyTask.due_on <= local(user),
        )
        .order_by(Course.exam_at, StudyTask.due_on, StudyTask.created_at, StudyTask.id)
    )
    return [(task, course) for task, course in rows]


def changed(plan: StudyPlan, facts: Sequence[Fact], ranking: Sequence[uuid.UUID]) -> bool:
    """True if new answers changed what matters most."""
    if [str(t) for t in ranking[:TOP]] != plan.ranking[:TOP]:
        return True
    before = plan.mastery
    return any(abs((f.mastery or 0) - (before.get(str(f.id)) or 0)) >= MASTERY_MOVED for f in facts)


# --- Approval --------------------------------------------------------------------------


def approval_of(db: Session, plan: StudyPlan) -> Approval | None:
    return db.scalar(select(Approval).where(Approval.plan_id == plan.id))


def ask_approval(db: Session, plan: StudyPlan) -> Approval:
    found = approval_of(db, plan)
    if found:
        return found
    course = db.get_one(Course, plan.course_id)
    expires = datetime.now(UTC) + APPROVAL_TIME
    row = Approval(
        user_id=plan.user_id,
        plan_id=plan.id,
        execution_id=plan.execution_id,
        status=ApprovalStatus.pending,
        expires_at=min(expires, course.exam_at) if course.exam_at else expires,
    )
    db.add(row)
    notices.add(
        db, plan.user_id, plan.course_id, NoticeType.approval, plan.id,
        f"A study plan for {course.title} waits for your answer", "plan",
    )  # fmt: skip
    db.flush()
    return row


def pending(db: Session, user_id: uuid.UUID) -> Sequence[tuple[Approval, StudyPlan]]:
    rows = db.execute(
        select(Approval, StudyPlan)
        .join(StudyPlan, StudyPlan.id == Approval.plan_id)
        .where(Approval.user_id == user_id, Approval.status == ApprovalStatus.pending)
        .order_by(Approval.created_at)
    ).all()
    return [(a, p) for a, p in rows if not expire_if_over(a, p)]


def expire_if_over(approval: Approval, plan: StudyPlan) -> bool:
    if approval.status == ApprovalStatus.pending and approval.expires_at < datetime.now(UTC):
        approval.status = ApprovalStatus.expired
        plan.status = PlanStatus.declined
    return approval.status == ApprovalStatus.expired


def decide(db: Session, user_id: uuid.UUID, approval_id: uuid.UUID, yes: bool) -> Approval:
    row = db.scalar(
        select(Approval)
        .where(Approval.id == approval_id, Approval.user_id == user_id)
        .with_for_update()
    )
    if row is None:
        raise NotFound("Request")
    plan = db.get_one(StudyPlan, row.plan_id)
    if expire_if_over(row, plan):
        db.commit()
        raise AppError(409, "expired", "This proposal is no longer open. Ask for a new plan.")
    if row.status != ApprovalStatus.pending:
        raise AppError(409, "already_decided", "You already answered this request")
    row.status = ApprovalStatus.approved if yes else ApprovalStatus.declined
    row.decided_at = datetime.now(UTC)
    if not yes:
        plan.status = PlanStatus.declined
    db.flush()
    if row.execution_id is None and yes:
        activate(db, plan)
    return row


# --- Tasks -----------------------------------------------------------------------------


@dataclass
class Study:
    passages: list[tuple[TopicSource, Hit]]
    learn_first: Sequence[Topic]
    next: StudyTask | None


def study(db: Session, task: StudyTask, plan: StudyPlan) -> Study:
    """What the student needs for this task: where their documents explain it, and what is next."""
    mine = (Topic.user_id == task.user_id, Topic.course_id == plan.course_id, ~Topic.removed)
    ids = [task.topic_id] if task.topic_id else []
    sources = _sources(db, task.user_id, ids)
    if ids and not sources:
        # The material of a larger topic is listed under its parts.
        parts = db.scalars(
            select(Topic.id).where(*mine, Topic.parent_id == task.topic_id).order_by(Topic.position)
        )
        sources = _sources(db, task.user_id, parts.all())
    hits = {h.chunk.id: h for h in documents.load(db, task.user_id, [s.chunk_id for s in sources])}
    passages = {s.chunk_id: (s, hits[s.chunk_id]) for s in sources if s.chunk_id in hits}
    learn_first = db.scalars(
        select(Topic)
        .join(TopicRelationship, TopicRelationship.from_topic == Topic.id)
        .where(
            *mine,
            TopicRelationship.to_topic.in_(ids),
            TopicRelationship.status != LinkStatus.rejected,
        )
        .order_by(Topic.position)
    ).all()
    day = local(db.get_one(User, task.user_id))
    coming = (
        t
        for t in tasks_of(db, plan)
        if t.id != task.id and t.status == TaskStatus.todo and t.due_on <= day
    )
    return Study(
        # In the order of the documents, as the student would read them.
        sorted(
            passages.values(),
            key=lambda p: (p[1].material.name, p[1].page.page_no, p[1].chunk.position),
        ),
        learn_first,
        next(coming, None),
    )


def _sources(
    db: Session, user_id: uuid.UUID, topic_ids: Sequence[uuid.UUID]
) -> Sequence[TopicSource]:
    return db.scalars(
        select(TopicSource).where(
            TopicSource.user_id == user_id, TopicSource.topic_id.in_(topic_ids)
        )
    ).all()


def get_task(db: Session, user_id: uuid.UUID, task_id: uuid.UUID) -> tuple[StudyTask, StudyPlan]:
    row = db.execute(
        select(StudyTask, StudyPlan)
        .join(StudyPlan, StudyPlan.id == StudyTask.plan_id)
        .where(StudyTask.id == task_id, StudyTask.user_id == user_id)
        .with_for_update()
    ).one_or_none()
    if row is None:
        raise NotFound("Task")
    return row[0], row[1]


def change_task(
    db: Session, task: StudyTask, plan: StudyPlan, status: TaskStatus | None, due_on: date | None
) -> None:
    """The student's own change. A draft can be changed too, before it is approved."""
    if plan.status not in (PlanStatus.active, PlanStatus.draft):
        raise AppError(409, "plan_closed", "This plan is not in use any more")
    if due_on and due_on != task.due_on:
        now = look(db, task.user_id, plan.course_id)
        if not now.today <= due_on < now.exam:
            message = "Choose a day from today until the day before the exam"
            raise AppError(422, "invalid_input", message, {"due_on": message})
        if _free_on(db, now, plan, due_on) < task.minutes:
            message = "That day has no free study time left"
            raise AppError(422, "invalid_input", message, {"due_on": message})
        task.due_on, task.missed_on = due_on, None
    if status and status != task.status:
        if status == TaskStatus.done and plan.status != PlanStatus.active:
            raise AppError(409, "plan_not_active", "Approve the plan first")
        task.status = status
        task.done_at = datetime.now(UTC) if status == TaskStatus.done else None
        task.proven = False
        if status == TaskStatus.done:
            check_done(db, task.user_id, plan)
    db.flush()


def _free_on(db: Session, now: Situation, plan: StudyPlan, day: date) -> int:
    mine = sum(
        t.minutes for t in tasks_of(db, plan) if t.due_on == day and t.status == TaskStatus.todo
    )
    return free_minutes(db, now).get(day, 0) - mine


def check_done(db: Session, user_id: uuid.UUID, plan: StudyPlan) -> list[StudyTask]:
    """Look for proof of the tasks that the student ticked: new answers on the topic."""
    since = plan.activated_at or plan.created_at
    answers = Counter(
        r.question.topic_id
        for r in mastery.results(db, user_id, plan.course_id)
        if r.answer.answered_at >= since
    )
    done = [t for t in tasks_of(db, plan) if t.status == TaskStatus.done]
    for task in done:
        if task.topic_id and answers[task.topic_id] >= PROOF:
            task.proven = True
    db.flush()
    return done


def tick_from_test(db: Session, test: Assessment) -> int:
    """A finished test does the tasks it covers, so the student need not tick them."""
    plan = current(db, test.user_id, test.course_id)
    if plan is None:
        return 0
    user = db.get_one(User, test.user_id)
    answers = Counter(
        r.question.topic_id
        for r in mastery.results(db, test.user_id, test.course_id)
        if r.test_id == test.id
    )
    ticked = 0
    used: set[uuid.UUID] = set()
    for task in tasks_of(db, plan):
        if task.status != TaskStatus.todo:
            continue
        if task.topic_id is None:
            whole = test.mode == Mode.mock and test.paper in (None, Paper.midterm, Paper.final)
            fits = whole and None not in used
        else:
            fits = (
                task.activity in (Activity.practice, Activity.revise)
                and answers[task.topic_id] >= PROOF
                and task.topic_id not in used
                # A revision that is planned for later has its purpose on that day.
                and (task.activity == Activity.practice or task.due_on <= local(user))
            )
        if fits:
            task.status, task.done_at, task.proven = TaskStatus.done, datetime.now(UTC), True
            used.add(task.topic_id)  # type: ignore[arg-type]
            ticked += 1
    db.flush()
    return ticked


def daily_check(db: Session, user_id: uuid.UUID) -> None:
    """Find missed tasks, give them another day, and tell the student. Safe to run again."""
    user = db.get_one(User, user_id)
    today = local(user)
    pending(db, user_id)  # closes the ones that are over
    plans = db.scalars(
        select(StudyPlan)
        .where(StudyPlan.user_id == user_id, StudyPlan.status == PlanStatus.active)
        .with_for_update()
    ).all()
    for plan in plans:
        course = db.get_one(Course, plan.course_id)
        try:
            now = look(db, user_id, plan.course_id)
        except CannotPlan:
            continue
        rows = tasks_of(db, plan)
        missed = [t for t in rows if t.status == TaskStatus.todo and t.due_on < today]
        if missed:
            _move_missed(db, now, plan, rows, missed)
        days = (now.exam - today).days
        if days in (7, 1):
            notices.add(
                db, user_id, course.id, NoticeType.exam_soon, f"{course.id}:{now.exam}:{days}",
                f"The exam in {course.title} is {'tomorrow' if days == 1 else 'in 7 days'}", "plan",
            )  # fmt: skip
        due = [t for t in tasks_of(db, plan) if t.status == TaskStatus.todo and t.due_on == today]
        if due:
            minutes = sum(t.minutes for t in due)
            what = "1 task" if len(due) == 1 else f"{len(due)} tasks"
            notices.add(
                db, user_id, course.id, NoticeType.tasks_today, f"{course.id}:{today}",
                f"{course.title}: {what} today, {minutes} minutes", "plan",
            )  # fmt: skip
    db.flush()


def _move_missed(
    db: Session, now: Situation, plan: StudyPlan, rows: list[StudyTask], missed: list[StudyTask]
) -> None:
    course, count = now.course, len(missed)
    what = "1 missed task" if count == 1 else f"{count} missed tasks"
    left = sum(t.status == TaskStatus.todo for t in rows)
    free = free_minutes(db, now)
    for t in rows:
        if t.status == TaskStatus.todo and t.due_on in free:
            free[t.due_on] -= t.minutes
    places: dict[uuid.UUID, date] = {}
    for t in missed:
        day = next((d for d, minutes in free.items() if minutes >= t.minutes), None)
        if day:
            free[day] -= t.minutes
            places[t.id] = day
    if count > LARGE_SHARE * left or len(places) < count:
        # Too much for a quiet change, so the student decides on a new plan.
        if _waiting(db, plan):
            return
        draft = make_draft(db, plan.user_id, plan.course_id, f"You have {what}")
        if not draft.large_because:
            draft.large_because = [f"It gives {what} a new place"]
        ask_approval(db, draft)
        return
    for t in missed:
        t.missed_on, t.due_on = t.missed_on or t.due_on, places[t.id]
    notices.add(
        db, plan.user_id, course.id, NoticeType.tasks_moved, f"{plan.id}:{now.today}",
        f"{course.title}: {what} moved to days with free time", "plan",
    )  # fmt: skip


def _waiting(db: Session, plan: StudyPlan) -> bool:
    return any(p.course_id == plan.course_id for _, p in pending(db, plan.user_id))


def everyone(db: Session) -> Sequence[uuid.UUID]:
    """Every real student. Row-level security hides their plans here, so each one is checked apart.

    The plans of sample students are checked when somebody opens one of them, so that hundreds of
    them do not keep the server busy every hour."""
    return db.scalars(select(User.id).where(User.id.not_in(select(SampleStudent.student_id)))).all()
