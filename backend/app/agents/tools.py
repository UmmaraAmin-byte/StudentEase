"""The 13 tools. Each one works for the student and course of the run, never for an ID that the
LLM names. The summaries are written by code from real results."""

import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.minds import Request, TestKind, Tool
from app.db.models import (
    Activity,
    Answer,
    Assessment,
    AssessmentItem,
    Course,
    MarkedBy,
    Mode,
    PlanStatus,
    Question,
    Readiness,
    Stage,
    Status,
    StudyPlan,
    StudyTask,
    TaskStatus,
    ToolCall,
)
from app.db.session import act_as
from app.services import (
    assessments,
    consents,
    documents,
    marking,
    mastery,
    materials,
    planning,
    plans,
    questions,
    readiness,
    topics,
)


class ToolError(Exception):
    """The tool cannot do this. Trying again would not help. The message is for the student."""


@dataclass
class Context:
    db: Session
    user_id: uuid.UUID
    course_id: uuid.UUID
    run_id: uuid.UUID
    call_id: uuid.UUID
    # The number that the LLM uses for each topic. Fixed at the start of the run.
    topics: Mapping[int, uuid.UUID]

    def chosen(self, numbers: list[int]) -> list[uuid.UUID]:
        wrong = [n for n in numbers if n not in self.topics]
        if wrong:
            raise ToolError(f"There is no topic number {wrong[0]}")
        return [self.topics[n] for n in dict.fromkeys(numbers)]


@dataclass
class Outcome:
    summary: str
    data: dict[str, Any] = field(default_factory=dict)
    # For tools that change something: read it back in a new session.
    check: Callable[[Session], bool] | None = None
    # A plan that needs the student's yes before it can become active.
    waiting_plan: uuid.UUID | None = None


def _list(names: list[str], most: int = 5) -> str:
    more = f" and {len(names) - most} more" if len(names) > most else ""
    return ", ".join(names[:most]) + more


def _count(n: int, one: str) -> str:
    return f"{n} {one}" if n == 1 else f"{n} {one}s"


# --- Reading ---------------------------------------------------------------------------


def get_course_materials(ctx: Context, ask: Request) -> Outcome:
    files, total, _ = materials.library(ctx.db, ctx.user_id, ctx.course_id, 100, 0)
    view = topics.read_map(ctx.db, ctx.user_id, ctx.course_id)
    numbers = {t: n for n, t in ctx.topics.items()}
    missing = [t for t in view.topics if t.coverage == "missing"]
    ready = sum(f.status == Status.ready for f in files)
    text = f"Found {_count(total, 'document')}, {ready} ready to use."
    if missing:
        text += f" No material on: {_list([t.topic.name for t in missing])}."
    return Outcome(
        text,
        {
            "documents": [
                {"name": f.name, "type": f.category, "status": f.status, "pages": f.page_count}
                for f in files[:30]
            ],
            "topics_without_material": [numbers.get(t.topic.id) for t in missing],
            "map_outdated": view.outdated,
        },
    )


def search_academic_sources(ctx: Context, ask: Request) -> Outcome:
    if not ask.query or not ask.query.strip():
        raise ToolError("There was nothing to search for")
    query = ask.query.strip()[:300]
    hits = documents.search(ctx.db, ctx.user_id, ctx.course_id, query, 5)
    if not hits:
        return Outcome(f"Found no passage on “{query}”.", {"passages": []})
    places = list(dict.fromkeys(f"{h.material.name}, {h.page.label}" for h in hits))
    return Outcome(
        f"Read {_count(len(hits), 'passage')} on “{query}” in {_list(places, 3)}.",
        {
            "passages": [
                {"document": h.material.name, "place": h.page.label, "text": h.chunk.text[:400]}
                for h in hits
            ]
        },
    )


def get_course_syllabus(ctx: Context, ask: Request) -> Outcome:
    view = topics.read_map(ctx.db, ctx.user_id, ctx.course_id)
    if not view.topics:
        raise ToolError("The course has no topics yet. Build the topic map first.")
    facts = plans.read_facts(ctx.db, ctx.user_id, ctx.course_id)
    share = planning.shares(facts)
    numbers = {t: n for n, t in ctx.topics.items()}
    ranked = sorted(share, key=lambda t: -share[t])
    names = {f.id: f.name for f in facts}
    top = [f"{names[t]} ({share[t] * 100:.0f}%)" for t in ranked]
    return Outcome(
        f"Read {_count(len(view.topics), 'topic')}. Largest in the exam: {_list(top, 3)}.",
        {
            "from_syllabus": bool(view.row and view.row.from_syllabus),
            "exam_share_percent": {
                str(numbers[t]): round(share[t] * 100, 1) for t in ranked if t in numbers
            },
            "learn_first": [
                [numbers[x.from_topic], numbers[x.to_topic]]
                for x in view.links
                if x.status != "rejected" and x.from_topic in numbers and x.to_topic in numbers
            ],
        },
    )


def _unmarked(ctx: Context) -> list[tuple[Assessment, Question, Answer]]:
    rows = ctx.db.execute(
        select(Assessment, Question, Answer)
        .join(AssessmentItem, AssessmentItem.assessment_id == Assessment.id)
        .join(Question, Question.id == AssessmentItem.question_id)
        .join(Answer, Answer.item_id == AssessmentItem.id)
        .where(
            Assessment.user_id == ctx.user_id,
            Assessment.course_id == ctx.course_id,
            Assessment.stage == Stage.marking,
            Answer.marks.is_(None),
        )
        .order_by(Assessment.created_at, AssessmentItem.position)
    ).all()
    return [(a, q, x) for a, q, x in rows]


def get_student_performance(ctx: Context, ask: Request) -> Outcome:
    results = mastery.results(ctx.db, ctx.user_id, ctx.course_id)
    facts = plans.read_facts(ctx.db, ctx.user_id, ctx.course_id)
    numbers = {t: n for n, t in ctx.topics.items()}
    rows: list[dict[str, Any]] = []
    for f in facts:
        mine = [r for r in results if r.question.topic_id == f.id]
        wrong = [r.answer.misconception for r in mine if r.answer.misconception]
        if f.id in numbers:
            rows.append(
                {
                    "topic": numbers[f.id],
                    "answers": len(mine),
                    "right": sum(r.right for r in mine),
                    "estimate_percent": round(f.mastery * 100)
                    if f.mastery is not None and f.answers >= mastery.ENOUGH
                    else None,
                    "mistakes": list(dict.fromkeys(wrong))[-2:],
                }
            )
    plan = plans.current(ctx.db, ctx.user_id, ctx.course_id)
    tasks = plans.tasks_of(ctx.db, plan)
    data: dict[str, Any] = {
        "topics": rows,
        "plan": {
            "version": plan.version,
            "done": sum(t.status == TaskStatus.done for t in tasks),
            "left": sum(t.status == TaskStatus.todo for t in tasks),
            "missed": sum(t.missed_on is not None for t in tasks if t.status == TaskStatus.todo),
        }
        if plan
        else None,
        "unmarked_answers": [
            {"answer": n, "question": q.body[:200]}
            for n, (_, q, _x) in enumerate(_unmarked(ctx), 1)
        ],
    }
    known = sorted(
        (f for f in facts if f.mastery is not None and f.answers >= mastery.ENOUGH),
        key=lambda f: f.mastery or 0,
    )
    try:
        now = plans.look(ctx.db, ctx.user_id, ctx.course_id)
        ranking = now.ranking
        data["most_important_first"] = [numbers[t] for t in ranking if t in numbers][:10]
        data["days_left"] = (now.exam - now.today).days
    except plans.CannotPlan as problem:
        data["planning_problem"] = str(problem)
    if not results:
        return Outcome("You have no test results in this course yet.", data)
    text = f"Read {_count(len(results), 'answer')}: {sum(r.right for r in results)} right."
    if known:
        weakest = [f"{f.name} ({(f.mastery or 0) * 100:.0f}%)" for f in known]
        text += f" Weakest topics: {_list(weakest, 3)}."
    if len(known) < len(planning.shares(facts)):
        text += " Some topics have too few answers for an estimate."
    return Outcome(text, data)


# --- Predictions and readiness ---------------------------------------------------------


def predict_topic_mastery(ctx: Context, ask: Request) -> Outcome:
    started = datetime.now(UTC) - timedelta(seconds=1)
    if not mastery.update(ctx.db, ctx.user_id, ctx.course_id):
        raise ToolError("There are no answers to predict from. A test comes first.")
    views = [v for v in mastery.read(ctx.db, ctx.user_id, ctx.course_id) if v.now]
    sure = [v for v in views if v.enough]
    numbers = {t: n for n, t in ctx.topics.items()}

    def check(db: Session) -> bool:
        stored = [v.now for v in mastery.read(db, ctx.user_id, ctx.course_id) if v.now]
        return bool(stored) and all(m.predicted_at >= started for m in stored)

    text = f"Predicted mastery for {_count(len(views), 'topic')}"
    text += f", {len(sure)} of them with enough answers."
    return Outcome(
        text,
        {
            "model": mastery.model_name(ctx.db, views),
            "topics": [
                {
                    "topic": numbers.get(v.topic.id),
                    "percent": round(v.now.probability * 100),
                    "range": [round(v.now.low * 100), round(v.now.high * 100)],
                    "enough_answers": v.enough,
                }
                for v in views
                if v.now
            ],
        },
        check,
    )


def generate_readiness_report(ctx: Context, ask: Request) -> Outcome:
    started = datetime.now(UTC) - timedelta(seconds=1)
    report = readiness.save(ctx.db, ctx.user_id, ctx.course_id)
    if report is None:
        raise ToolError("The course has no topics yet, so readiness cannot be calculated.")
    span = f"{report.low:.0f} to {report.high:.0f}%"
    if report.score is None:
        text = f"Too few topics have enough answers for one number. The range is {span}."
        text += f" Missing: {_list([t.name for t in report.missing], 3)}."
    else:
        text = f"You are {report.score:.0f}% ready ({span})."

    def check(db: Session) -> bool:
        return bool(
            db.scalar(
                select(Readiness.id).where(
                    Readiness.course_id == ctx.course_id, Readiness.created_at >= started
                )
            )
        )

    return Outcome(
        text,
        {"score": report.score, "low": report.low, "high": report.high, "covered": report.coverage},
        check,
    )


# --- Tests -----------------------------------------------------------------------------


def generate_assessment(ctx: Context, ask: Request) -> Outcome:
    row = ctx.db.scalar(select(Assessment).where(Assessment.tool_call_id == ctx.call_id))
    if row is None:  # a repeated step finds the test that it made before
        course = ctx.db.scalars(select(Course).where(Course.id == ctx.course_id)).one()
        chosen = ctx.chosen(ask.topics)
        have = {t.id for t in questions.topics_with_material(ctx.db, ctx.user_id, ctx.course_id)}
        chosen = [t for t in chosen if t in have]
        if ask.topics and not chosen:
            raise ToolError("Your documents do not cover these topics, so no test can be made")
        mode = Mode.diagnostic if ask.test_kind == TestKind.diagnostic else Mode.quiz
        row = assessments.create(
            ctx.db,
            course,
            mode,
            chosen,
            sorted(questions.KEYED),
            None,
            max(3, min(ask.count or 10, 20)),
            None,
            tool_call_id=ctx.call_id,
        )
    name = "a diagnostic test" if row.mode == Mode.diagnostic else "a practice quiz"
    text = f"Prepared {name} with {_count(row.question_count, 'question')}. Start it when you like."

    def check(db: Session) -> bool:
        stored = db.scalar(select(Assessment).where(Assessment.tool_call_id == ctx.call_id))
        return stored is not None and stored.stage != Stage.failed

    return Outcome(text, {"test_id": str(row.id), "mode": row.mode}, check)


def evaluate_student_answer(ctx: Context, ask: Request) -> Outcome:
    waiting = _unmarked(ctx)
    if not ask.answer or not 1 <= ask.answer <= len(waiting):
        raise ToolError("There is no unmarked answer with this number")
    consents.require_ai(ctx.db, ctx.user_id)
    _, question, answer = waiting[ask.answer - 1]
    ctx.db.commit()  # frees the database while the LLM works
    mark = marking.mark_written(ctx.user_id, [(question, answer.text)])[0]
    act_as(ctx.db, ctx.user_id)
    if mark is None:
        raise ToolError("The answer could not be marked by its rubric")
    return Outcome(
        f"Estimated {mark.marks:g} of {_count(question.max_marks, 'mark')} for one written answer.",
        {
            "answer": ask.answer,
            "answer_id": str(answer.id),
            "marks": mark.marks,
            "points": mark.points,
            "feedback": mark.feedback,
            "misconception": mark.misconception,
            "confidence": mark.confidence,
        },
    )


def record_assessment_result(ctx: Context, ask: Request) -> Outcome:
    """The marks come from the log of this run. The LLM cannot name them."""
    call = ctx.db.scalar(
        select(ToolCall)
        .where(
            ToolCall.execution_id == ctx.run_id,
            ToolCall.tool == Tool.evaluate_student_answer,
            ToolCall.status == "done",
            ToolCall.result["answer"].as_integer() == (ask.answer or 0),
        )
        .order_by(ToolCall.position.desc())
        .limit(1)
    )
    if call is None:
        raise ToolError("This answer was not evaluated in this run")
    found = call.result
    answer = ctx.db.scalar(
        select(Answer)
        .where(Answer.id == uuid.UUID(found["answer_id"]), Answer.user_id == ctx.user_id)
        .with_for_update()
    )
    if answer is None:
        raise ToolError("The answer does not exist any more")
    if answer.marks is None:
        marking.Mark(
            marks=found["marks"],
            points=found["points"],
            feedback=found["feedback"],
            misconception=found["misconception"],
            confidence=marking.Confidence(found["confidence"]),
        ).put_on(answer)
        ctx.db.flush()
        test = ctx.db.scalars(
            select(Assessment)
            .join(AssessmentItem, AssessmentItem.assessment_id == Assessment.id)
            .where(AssessmentItem.id == answer.item_id)
        ).one()
        assessments.close_if_marked(ctx.db, test)

    def check(db: Session) -> bool:
        stored = db.get(Answer, uuid.UUID(found["answer_id"]))
        return stored is not None and stored.marked_by == MarkedBy.ai

    return Outcome(f"Saved the estimate of {found['marks']:g} for one written answer.", {}, check)


# --- Plans -----------------------------------------------------------------------------


def _advice(ctx: Context, ask: Request) -> dict[uuid.UUID, tuple[Activity, str]]:
    found: dict[uuid.UUID, tuple[Activity, str]] = {}
    for a in ask.topic_advice:
        topic = ctx.topics.get(a.topic)
        if topic and a.start in (Activity.read, Activity.practice):
            found[topic] = (a.start, a.advice.strip())
    return found


def _propose(ctx: Context, ask: Request, reason: str) -> Outcome:
    plan = ctx.db.scalar(
        select(StudyPlan).where(
            StudyPlan.execution_id == ctx.run_id, StudyPlan.status == PlanStatus.draft
        )
    )
    if plan is None:
        plan = plans.make_draft(
            ctx.db, ctx.user_id, ctx.course_id, reason, ctx.run_id, _advice(ctx, ask)
        )
    return offer(ctx.db, plan)


def offer(db: Session, plan: StudyPlan) -> Outcome:
    """Put a small change in place. A large one waits for the student."""
    tasks = plans.tasks_of(db, plan)
    minutes = sum(t.minutes for t in tasks)
    text = f"Plan {plan.version} has {_count(len(tasks), 'task')}, {minutes / 60:.0f} hours in all."
    data = {"plan_id": str(plan.id), "version": plan.version, "left_out": plan.left_out}
    if plan.large_because:
        plans.ask_approval(db, plan)
        return Outcome(text, data | {"needs_approval": plan.large_because}, None, plan.id)
    plans.activate(db, plan)
    return Outcome(f"{text} It is active now.", data, is_active(plan.id))


def is_active(plan_id: uuid.UUID) -> Callable[[Session], bool]:
    def check(db: Session) -> bool:
        status = db.scalar(select(StudyPlan.status).where(StudyPlan.id == plan_id))
        return status == PlanStatus.active

    return check


def create_study_plan(ctx: Context, ask: Request) -> Outcome:
    if plans.current(ctx.db, ctx.user_id, ctx.course_id):
        raise ToolError("There is a plan already. It can be updated.")
    return _propose(ctx, ask, "The first plan for this course")


def update_study_plan(ctx: Context, ask: Request) -> Outcome:
    if plans.current(ctx.db, ctx.user_id, ctx.course_id) is None:
        raise ToolError("There is no plan to update. Create one first.")
    return _propose(ctx, ask, ask.reason.strip() or "New results")


def schedule_revision(ctx: Context, ask: Request) -> Outcome:
    """Start the revision days of some topics again, in the free time of the active plan."""
    plan = plans.current(ctx.db, ctx.user_id, ctx.course_id)
    if plan is None:
        raise ToolError("There is no active plan. Create one first.")
    chosen = ctx.chosen(ask.topics)
    if not chosen:
        raise ToolError("No topic was named")
    added = plans.restart_revision(ctx.db, plan, chosen)
    if not added:
        raise ToolError("There is no free time for more revision before the exam")
    ids = [t.id for t in added]

    def check(db: Session) -> bool:
        return len(db.scalars(select(StudyTask.id).where(StudyTask.id.in_(ids))).all()) == len(ids)

    names = {f.id: f.name for f in plans.read_facts(ctx.db, ctx.user_id, ctx.course_id)}
    first = min(t.due_on for t in added)
    return Outcome(
        f"Planned {_count(len(added), 'revision')} for {_list([names[t] for t in chosen], 3)}. "
        f"The first is on {first.day} {first:%B}.",
        {"days": [str(t.due_on) for t in added]},
        check,
    )


def verify_task_completion(ctx: Context, ask: Request) -> Outcome:
    plan = plans.current(ctx.db, ctx.user_id, ctx.course_id)
    if plan is None:
        raise ToolError("There is no active plan, so there are no tasks to check.")
    done = plans.check_done(ctx.db, ctx.user_id, plan)
    if not done:
        return Outcome("No task of the plan is finished yet.", {"done": 0})
    proven = sum(t.proven for t in done)
    numbers = {t: n for n, t in ctx.topics.items()}
    text = f"{_count(len(done), 'finished task')}: {proven} supported by new answers"
    text += f", {len(done) - proven} only ticked by you." if proven < len(done) else "."
    unproven = {t.topic_id for t in done if t.topic_id and not t.proven}
    return Outcome(
        text,
        {
            "done": len(done),
            "supported": proven,
            "topics_without_proof": sorted(numbers[t] for t in unproven if t in numbers),
        },
    )


RUN: dict[Tool, Callable[[Context, Request], Outcome]] = {
    Tool.get_course_materials: get_course_materials,
    Tool.search_academic_sources: search_academic_sources,
    Tool.get_course_syllabus: get_course_syllabus,
    Tool.get_student_performance: get_student_performance,
    Tool.predict_topic_mastery: predict_topic_mastery,
    Tool.generate_assessment: generate_assessment,
    Tool.evaluate_student_answer: evaluate_student_answer,
    Tool.record_assessment_result: record_assessment_result,
    Tool.create_study_plan: create_study_plan,
    Tool.update_study_plan: update_study_plan,
    Tool.schedule_revision: schedule_revision,
    Tool.verify_task_completion: verify_task_completion,
    Tool.generate_readiness_report: generate_readiness_report,
}
