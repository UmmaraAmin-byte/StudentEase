"""The life of a run: start, wait, go on, stop. The work itself happens in the worker."""

import logging
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command
from sqlalchemy import ColumnElement, select
from sqlalchemy.exc import NoResultFound
from sqlalchemy.orm import Session

from app.agents.graph import MOST_CALLS, MOST_STEPS, Cancelled, State, Team
from app.config import get_settings
from app.db.models import (
    AgentRun,
    CallStatus,
    Course,
    NoticeType,
    PlanStatus,
    RunStatus,
    StudyPlan,
    ToolCall,
    Topic,
    Trigger,
)
from app.db.session import act_as, get_engine
from app.errors import AppError, NotFound
from app.platform import llm
from app.services import consents, notices, plans

log = logging.getLogger("examready")
WORKING = (RunStatus.queued, RunStatus.running)
WAITING = (RunStatus.waiting_approval, RunStatus.waiting_student)
STUCK_AFTER = timedelta(minutes=30)
UPDATE_GOAL = "My new results changed what matters most. Update my study plan."


# --- From the web app ------------------------------------------------------------------


def start(db: Session, course: Course, goal: str, trigger: Trigger = Trigger.student) -> AgentRun:
    consents.require_ai(db, course.user_id)
    # Two clicks must not start two runs.
    db.scalar(select(Course.id).where(Course.id == course.id).with_for_update(key_share=True))
    for other in db.scalars(
        select(AgentRun).where(
            AgentRun.user_id == course.user_id,
            AgentRun.course_id == course.id,
            AgentRun.status.in_((*WORKING, *WAITING)),
        )
    ):
        if other.status in WORKING and other.status_at > datetime.now(UTC) - STUCK_AFTER:
            raise AppError(409, "already_working", "The agents already work on this course")
        cancel(db, other)
    run = AgentRun(
        user_id=course.user_id,
        course_id=course.id,
        goal=goal,
        trigger=trigger,
        status=RunStatus.queued,
        outcome=[],
        steps=0,
        tokens=0,
    )
    db.add(run)
    _queue(db, run)
    return run


def get(db: Session, user_id: uuid.UUID, run_id: uuid.UUID, lock: bool = False) -> AgentRun:
    query = select(AgentRun).where(AgentRun.id == run_id, AgentRun.user_id == user_id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    run = db.scalar(query)
    if run is None:
        raise NotFound("Run")
    return run


def list_all(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> Sequence[AgentRun]:
    return db.scalars(
        select(AgentRun)
        .where(AgentRun.user_id == user_id, AgentRun.course_id == course_id)
        .order_by(AgentRun.created_at.desc())
        .limit(50)
    ).all()


def calls(db: Session, run: AgentRun) -> Sequence[ToolCall]:
    return db.scalars(
        select(ToolCall).where(ToolCall.execution_id == run.id).order_by(ToolCall.position)
    ).all()


def reply(db: Session, run: AgentRun, answer: str) -> None:
    if run.status != RunStatus.waiting_student:
        raise AppError(409, "no_question", "The agents are not waiting for an answer")
    run.answer = answer
    _queue(db, run)


def cancel(db: Session, run: AgentRun) -> None:
    if run.status not in (*WORKING, *WAITING, RunStatus.stopped, RunStatus.failed):
        raise AppError(409, "already_over", "This run is already over")
    set_status(run, RunStatus.cancelled)
    # A proposal of a cancelled run must not be approved later.
    for plan in db.scalars(
        select(StudyPlan).where(
            StudyPlan.execution_id == run.id, StudyPlan.status == PlanStatus.draft
        )
    ):
        plans.close_draft(db, plan)
    for call in calls(db, run):
        if call.status == CallStatus.running:
            call.status, call.summary = CallStatus.declined, "You cancelled this run."
    run.outcome = outcome(db, run)
    db.flush()


def resume(db: Session, run: AgentRun) -> None:
    """Go on after a limit or a failure, with new limits."""
    stuck = run.status in WORKING and run.status_at < datetime.now(UTC) - STUCK_AFTER
    if run.status not in (RunStatus.stopped, RunStatus.failed) and not stuck:
        raise AppError(409, "not_stopped", "This run does not need to be resumed")
    consents.require_ai(db, run.user_id)
    run.steps, run.tokens = 0, 0
    _queue(db, run)


def after_decision(db: Session, user_id: uuid.UUID, run_id: uuid.UUID | None) -> None:
    """The student answered a proposal, so the run that made it goes on."""
    if run_id is None:
        return
    run = get(db, user_id, run_id, lock=True)
    if run.status in (*WAITING, *WORKING):
        _queue(db, run)


def set_status(run: AgentRun, status: RunStatus, note: str | None = None) -> None:
    run.status, run.note, run.status_at = status, note, datetime.now(UTC)


def _queue(db: Session, run: AgentRun) -> None:
    set_status(run, RunStatus.queued)
    db.commit()
    act_as(db, run.user_id)
    from app.workers import tasks

    try:
        tasks.run_agents.delay(str(run.user_id), str(run.id))
    except tasks.QUEUE_ERRORS:
        log.exception("The job queue is not reachable")
        set_status(run, RunStatus.failed, "The run could not be started. Try again.")
    db.flush()
    db.refresh(run)


# --- In the worker ---------------------------------------------------------------------


@contextmanager
def _saver() -> Iterator[PostgresSaver]:
    """Where LangGraph keeps the state."""
    url = get_settings().database_url.replace("+psycopg", "", 1)
    with PostgresSaver.from_conn_string(url) as saver:
        yield saver


@contextmanager
def _alone(run_id: uuid.UUID) -> Iterator[PostgresSaver]:
    """Only one worker at a time goes on with a run. The lock ends with the connection."""
    with _saver() as saver:
        saver.conn.execute("SELECT pg_advisory_lock(hashtext(%s))", (str(run_id),))  # type: ignore[union-attr]
        yield saver


def prepare_storage() -> None:
    """Create or update LangGraph's own tables. Runs together with the migrations."""
    with _saver() as saver:
        saver.setup()


def ids(db: Session, user_id: uuid.UUID, *only: ColumnElement[bool]) -> Sequence[uuid.UUID]:
    """All runs of the student, or those of some courses."""
    query = select(AgentRun.id).join(Course).where(AgentRun.user_id == user_id, *only)
    return db.scalars(query).all()


def forget(run_ids: Sequence[uuid.UUID]) -> None:
    """Delete the detailed state of runs. Their log stays until the student deletes it."""
    if not run_ids:
        return
    with _saver() as saver:
        for run_id in run_ids:
            saver.delete_thread(str(run_id))


def work(user_id: uuid.UUID, run_id: uuid.UUID) -> None:
    """Work until the goal is reached, a limit is hit, or the student is needed."""

    @contextmanager
    def session() -> Iterator[Session]:
        with Session(get_engine(), expire_on_commit=False) as db:
            act_as(db, user_id)
            yield db

    def save(status: RunStatus, note: str | None = None) -> None:
        with session() as db:
            run = db.scalar(select(AgentRun).where(AgentRun.id == run_id).with_for_update())
            if run is None or run.status == RunStatus.cancelled:
                return
            set_status(run, status, note)
            run.outcome = outcome(db, run)
            _tell(db, run)
            db.commit()

    with _alone(run_id) as saver:
        with session() as db:
            run = db.scalar(select(AgentRun).where(AgentRun.id == run_id).with_for_update())
            # A second message about the same run finds it finished or waiting, and does nothing.
            if run is None or run.status not in WORKING:
                return
            set_status(run, RunStatus.running)
            topics = db.scalars(
                select(Topic.id)
                .where(Topic.course_id == run.course_id, Topic.removed.is_(False))
                .order_by(Topic.position, Topic.created_at)
            ).all()
            db.commit()
        graph = Team(run_id, user_id, session).build(saver)
        config = {
            "configurable": {"thread_id": str(run_id)},
            # Our own count of the steps ends the run first.
            "recursion_limit": 2 * MOST_STEPS,
        }
        before = graph.get_state(config)
        start: State | Command[str] | None = None
        if not before.values:
            start = {"topics": [str(t) for t in topics], "log": [], "calls": 0, "seconds": 0}
        elif before.values.get("end"):
            # A limit ended it. It goes on with what is left to do, and with a new allowance.
            left = before.values.get("wishes") or before.values.get("waiting")
            graph.update_state(
                config,
                {"end": None, "seconds": 0, "allowed": before.values.get("calls", 0) + MOST_CALLS},
                as_node="act" if left else "ask",
            )
        try:
            graph.invoke(start, config)
        except Cancelled:
            saver.delete_thread(str(run_id))
            return
        except llm.DailyLimitReached:
            save(RunStatus.failed, "Today's AI limit is used up. Go on tomorrow.")
            return
        except llm.LlmUnavailable as error:
            log.warning("The agents stopped: %s", error)
            save(RunStatus.failed, "The AI service is busy or its free limit is used up.")
            return
        except NoResultFound:
            # The student deleted the course or the account meanwhile. Nothing may stay behind.
            with session() as db:
                if db.get(AgentRun, run_id):
                    raise
            saver.delete_thread(str(run_id))
            return
        after = graph.get_state(config)
        if after.next == ("approval",):
            save(RunStatus.waiting_approval)
        elif after.next == ("ask",):
            save(RunStatus.waiting_student)
        elif after.values.get("end") == "done":
            # Without any result, the only thing to tell is why nothing was done.
            nothing = not after.values.get("calls")
            save(RunStatus.finished, after.values.get("task") if nothing else None)
            saver.delete_thread(str(run_id))
        else:
            save(RunStatus.stopped, after.values.get("end"))


def outcome(db: Session, run: AgentRun) -> list[dict[str, str]]:
    """The final message: one line for each tool call that mattered, from the log rows."""
    lines: dict[str, dict[str, str]] = {}
    for call in calls(db, run):
        if call.status == CallStatus.refused:
            continue
        # A later try of the same tool replaces a failed one.
        key = call.tool
        if key in lines and lines[key]["status"] == CallStatus.done:
            key = f"{call.tool}:{call.position}"
        lines[key] = {"status": call.status, "text": call.summary}
    return list(lines.values())


def _tell(db: Session, run: AgentRun) -> None:
    course = db.get_one(Course, run.course_id)
    page = f"agents/{run.id}"
    if run.status == RunStatus.waiting_student:
        notices.add(
            db, run.user_id, course.id, NoticeType.question, f"{run.id}:{run.steps}",
            f"{course.title}: the agents have a question for you", page,
        )  # fmt: skip
    elif run.status in (RunStatus.finished, RunStatus.stopped, RunStatus.failed):
        word = "finished" if run.status == RunStatus.finished else "stopped"
        notices.add(
            db, run.user_id, course.id, NoticeType.run_finished, f"{run.id}:{run.status_at}",
            f"{course.title}: the agents {word}", page,
        )  # fmt: skip


# --- After new results -----------------------------------------------------------------


def after_results(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> None:
    """If a test changed what matters most, the agents work on a new version of the plan."""
    plan = plans.current(db, user_id, course_id)
    if plan is None:
        return
    try:
        now = plans.look(db, user_id, course_id)
    except plans.CannotPlan:
        return
    if not plans.changed(plan, now.facts, list(now.ranking)):
        return
    try:
        start(db, now.course, UPDATE_GOAL, Trigger.assessment)
    except AppError as problem:
        # Without AI, or while other agents work, the student hears about it instead.
        log.info("The plan was not updated: %s", problem.code)
        notices.add(
            db, user_id, course_id, NoticeType.plan_outdated, f"{plan.id}",
            f"{now.course.title}: your results changed. Update your study plan.", "plan",
        )  # fmt: skip
    db.flush()
