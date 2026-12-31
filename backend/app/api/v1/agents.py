import uuid

from fastapi import APIRouter
from sqlalchemy import select

from app.agents import runs
from app.api.deps import CurrentUser, Db
from app.api.v1.plans import approval_out
from app.api.v1.schemas import CallOut, OutcomeLine, ReplyIn, RunDetail, RunIn, RunOut
from app.db.models import AgentRun, Approval, ApprovalStatus, RunStatus, StudyPlan
from app.services import academics

router = APIRouter(tags=["agents"])


def _detail(db: Db, run: AgentRun) -> RunDetail:
    waiting = None
    if run.status == RunStatus.waiting_approval:
        waiting = db.execute(
            select(Approval, StudyPlan)
            .join(StudyPlan, StudyPlan.id == Approval.plan_id)
            .where(Approval.execution_id == run.id, Approval.status == ApprovalStatus.pending)
        ).first()
    out = RunOut.model_validate(run)
    if run.status != RunStatus.waiting_student:
        out.question = None
    return RunDetail(
        **out.model_dump(),
        outcome=[OutcomeLine.model_validate(line) for line in run.outcome],
        calls=[CallOut.model_validate(c) for c in runs.calls(db, run)],
        approval=approval_out(*waiting) if waiting else None,
    )


@router.post("/courses/{course_id}/agent-runs", status_code=202)
def start_run(course_id: uuid.UUID, body: RunIn, user: CurrentUser, db: Db) -> RunOut:
    course = academics.get_course(db, user.id, course_id)
    return RunOut.model_validate(runs.start(db, course, body.goal))


@router.get("/courses/{course_id}/agent-runs")
def list_runs(course_id: uuid.UUID, user: CurrentUser, db: Db) -> list[RunOut]:
    academics.get_course(db, user.id, course_id)
    return [RunOut.model_validate(r) for r in runs.list_all(db, user.id, course_id)]


@router.get("/agent-runs/{run_id}")
def read_run(run_id: uuid.UUID, user: CurrentUser, db: Db) -> RunDetail:
    return _detail(db, runs.get(db, user.id, run_id))


@router.post("/agent-runs/{run_id}/reply")
def reply(run_id: uuid.UUID, body: ReplyIn, user: CurrentUser, db: Db) -> RunDetail:
    run = runs.get(db, user.id, run_id, lock=True)
    runs.reply(db, run, body.text)
    return _detail(db, run)


@router.post("/agent-runs/{run_id}/cancel")
def cancel(run_id: uuid.UUID, user: CurrentUser, db: Db) -> RunDetail:
    run = runs.get(db, user.id, run_id, lock=True)
    runs.cancel(db, run)
    return _detail(db, run)


@router.post("/agent-runs/{run_id}/resume")
def resume(run_id: uuid.UUID, user: CurrentUser, db: Db) -> RunDetail:
    """Go on with a run that hit a limit or a failure."""
    run = runs.get(db, user.id, run_id, lock=True)
    runs.resume(db, run)
    return _detail(db, run)
