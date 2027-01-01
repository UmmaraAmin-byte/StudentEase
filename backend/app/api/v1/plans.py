import uuid

from fastapi import APIRouter
from sqlalchemy import select

from app.agents import runs
from app.api.deps import CurrentUser, Db
from app.api.v1.schemas import (
    ApprovalIn,
    ApprovalOut,
    PlanOut,
    PlanPage,
    StudyOut,
    StudyPassage,
    TaskOut,
    TaskPatch,
    TodayTask,
    TopicRef,
)
from app.db.models import AgentRun, Approval, StudyPlan, StudyTask, Topic
from app.services import academics, plans

router = APIRouter(tags=["study plan"])


def _tasks(db: Db, rows: list[StudyTask]) -> list[TaskOut]:
    ids = {t.topic_id for t in rows if t.topic_id}
    names = {t.id: t.name for t in db.scalars(select(Topic).where(Topic.id.in_(ids)))}
    return [
        TaskOut(
            id=t.id,
            topic_id=t.topic_id,
            topic=names.get(t.topic_id) if t.topic_id else None,
            activity=t.activity,
            due_on=t.due_on,
            minutes=t.minutes,
            status=t.status,
            evidence=t.evidence,
            advice=t.advice,
            interval_days=t.interval_days,
            missed_on=t.missed_on,
            proven=t.proven,
        )
        for t in rows
    ]


def _plan(db: Db, row: StudyPlan) -> PlanOut:
    return PlanOut(
        id=row.id,
        version=row.version,
        status=row.status,
        reason=row.reason,
        exam_on=row.exam_on,
        goal=row.goal,
        left_out=row.left_out,
        large_because=row.large_because,
        activated_at=row.activated_at,
        tasks=_tasks(db, plans.tasks_of(db, row)),
    )


def approval_out(row: Approval, plan: StudyPlan) -> ApprovalOut:
    return ApprovalOut(
        id=row.id,
        plan_id=row.plan_id,
        execution_id=row.execution_id,
        course_id=plan.course_id,
        status=row.status,
        expires_at=row.expires_at,
    )


@router.get("/courses/{course_id}/plan")
def read_plan(course_id: uuid.UUID, user: CurrentUser, db: Db) -> PlanPage:
    academics.get_course(db, user.id, course_id)
    active = plans.current(db, user.id, course_id)
    waiting = next((x for x in plans.pending(db, user.id) if x[1].course_id == course_id), None)
    problem, outdated = None, False
    try:
        now = plans.look(db, user.id, course_id)
        outdated = active is not None and plans.is_outdated(active, now)
    except plans.CannotPlan as reason:
        problem = str(reason)
    working = (AgentRun.course_id == course_id, AgentRun.status.in_(runs.WORKING))
    return PlanPage(
        today=plans.local(user),
        problem=problem,
        outdated=outdated,
        working_run_id=next(iter(runs.ids(db, user.id, *working)), None),
        can_undo=plans.can_undo(db, user.id, course_id),
        active=_plan(db, active) if active else None,
        proposal=_plan(db, waiting[1]) if waiting else None,
        approval=approval_out(*waiting) if waiting else None,
    )


@router.post("/courses/{course_id}/plan/undo")
def undo_plan(course_id: uuid.UUID, user: CurrentUser, db: Db) -> PlanOut:
    """Go back to the plan before, as long as no work was done on the new one."""
    academics.get_course(db, user.id, course_id)
    return _plan(db, plans.undo(db, user.id, course_id))


@router.get("/study-tasks/{task_id}")
def read_task(task_id: uuid.UUID, user: CurrentUser, db: Db) -> StudyOut:
    """The passages and the next step for one task."""
    task, plan = plans.get_task(db, user.id, task_id)
    found = plans.study(db, task, plan)
    return StudyOut(
        course_id=plan.course_id,
        task=_tasks(db, [task])[0],
        passages=[
            StudyPassage(
                material_id=hit.material.id,
                material_name=hit.material.name,
                page_no=hit.page.page_no,
                page_label=hit.page.label,
                quote=source.quote,
                concept=source.concept,
                heading=hit.chunk.heading,
                text=hit.chunk.text,
            )
            for source, hit in found.passages
        ],
        learn_first=[TopicRef(id=t.id, name=t.name) for t in found.learn_first],
        next=_tasks(db, [found.next])[0] if found.next else None,
    )


@router.patch("/study-tasks/{task_id}")
def change_task(task_id: uuid.UUID, body: TaskPatch, user: CurrentUser, db: Db) -> TaskOut:
    task, plan = plans.get_task(db, user.id, task_id)
    plans.change_task(db, task, plan, body.status, body.due_on)
    return _tasks(db, [task])[0]


@router.get("/me/today")
def read_today(user: CurrentUser, db: Db) -> list[TodayTask]:
    """The open tasks of all courses that are due today or were missed."""
    rows = plans.due_today(db, user)
    shown = _tasks(db, [task for task, _ in rows])
    return [
        TodayTask(**out.model_dump(), course_id=course.id, course=course.title)
        for out, (_, course) in zip(shown, rows, strict=True)
    ]


@router.get("/approvals")
def list_approvals(user: CurrentUser, db: Db) -> list[ApprovalOut]:
    return [approval_out(a, p) for a, p in plans.pending(db, user.id)]


@router.post("/approvals/{approval_id}")
def decide(approval_id: uuid.UUID, body: ApprovalIn, user: CurrentUser, db: Db) -> ApprovalOut:
    row = plans.decide(db, user.id, approval_id, body.approve)
    plan = db.get_one(StudyPlan, row.plan_id)
    out = approval_out(row, plan)
    runs.after_decision(db, user.id, row.execution_id)
    return out
