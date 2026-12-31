"""The agent loop as a LangGraph graph.

    orchestrate ─► specialist ─► act ─► orchestrate ...
         │                        └► approval ─► activate ─► act
         └► ask (the student) ─► orchestrate

The LLM proposes in `orchestrate` and `specialist`. Everything else is code: what is allowed,
whether it worked, and when to stop. After each step the state is saved, so a run goes on where it
was after a restart. A step can run twice then, so each tool call has a fixed number, and a call
that is already in the log is not made again.
"""

import json
import logging
import time
import uuid
from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Any, TypedDict

import redis
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.agents import minds, tools
from app.agents.minds import ALLOWED, Agent, Next, Request
from app.db.models import (
    AgentRun,
    ApprovalStatus,
    CallStatus,
    Course,
    PlanStatus,
    RunStatus,
    StudyPlan,
    TaskStatus,
    ToolCall,
)
from app.errors import AppError
from app.platform import llm
from app.services import mastery, plans
from app.services.passages import plain

log = logging.getLogger("examready")

MOST_STEPS = 40
MOST_CALLS = 25
SAME_CALL = 2
RETRIES = 2
WORKING_SECONDS = 600
MOST_TOKENS = 150_000
MOST_QUESTIONS = 3
LOG_ENTRY = 1500  # characters of one result that the LLM sees
TEMPORARY = (mastery.PredictionUnavailable, llm.LlmUnavailable, OperationalError, redis.RedisError)

OpenSession = Callable[[], AbstractContextManager[Session]]


class Cancelled(Exception):
    pass


class State(TypedDict, total=False):
    """IDs and short texts only. No documents."""

    topics: list[str]
    log: list[str]
    calls: int
    allowed: int  # calls. It grows when the student lets a stopped run go on.
    seen: dict[str, int]
    to: str  # the node that the orchestrator chose
    agent: str
    task: str
    wishes: list[dict[str, Any]]
    waiting: dict[str, str] | None  # the call and the plan that need the student's yes
    questions: int
    seconds: float
    end: str | None


def brief(db: Session, run: AgentRun, topic_ids: list[str]) -> str:
    """What every agent may know from the start. It holds no name and no ID."""
    course = db.get_one(Course, run.course_id)
    facts = {str(f.id): f for f in plans.read_facts(db, run.user_id, run.course_id)}
    plan = plans.current(db, run.user_id, run.course_id)
    lines = [f"Course: {plain(course.title)}"]
    try:
        now = plans.look(db, run.user_id, run.course_id)
        lines.append(f"Days until the exam: {(now.exam - now.today).days}")
        lines.append(f"Target grade: {now.goal * 100:.0f}%")
        lines.append(f"Study time a day: {now.user.daily_minutes} minutes")
    except plans.CannotPlan as problem:
        lines.append(f"A plan is not possible now: {problem}")
    lines.append(f"Answers so far: {sum(f.answers for f in facts.values())}")
    if plan:
        left = sum(t.status == TaskStatus.todo for t in plans.tasks_of(db, plan))
        lines.append(f"Active study plan: version {plan.version} with {left} tasks left")
    else:
        lines.append("Active study plan: none")
    lines.append("Topics:")
    lines += [
        f"{n}. {plain(facts[t].name)}{'' if facts[t].has_material else ' (no material)'}"
        for n, t in enumerate(topic_ids, 1)
        if t in facts
    ]
    return "\n".join(lines)


def entry(agent: str, tool: str, status: str, summary: str, data: dict[str, Any]) -> str:
    shown = {k: v for k, v in data.items() if not k.endswith("_id")}
    detail = f" {plain(json.dumps(shown, default=str))}" if shown else ""
    return f"[{agent}] {tool}: {status}. {plain(summary)}{detail}"[:LOG_ENTRY]


class Team:
    """The nodes of the graph for one run."""

    def __init__(self, run_id: uuid.UUID, user_id: uuid.UUID, session: OpenSession) -> None:
        self.run_id, self.user_id, self.session = run_id, user_id, session

    def build(self, saver: Any) -> Any:
        graph = StateGraph(State)
        for name in ("orchestrate", "specialist", "act", "ask", "approval", "activate"):
            graph.add_node(name, self._timed(getattr(self, name)))
        graph.add_edge(START, "orchestrate")
        graph.add_conditional_edges("orchestrate", self._after_orchestrate)
        graph.add_conditional_edges("specialist", self._after_work)
        graph.add_conditional_edges("act", self._after_work)
        graph.add_conditional_edges("activate", self._after_work)
        graph.add_edge("ask", "orchestrate")
        graph.add_edge("approval", "activate")
        return graph.compile(checkpointer=saver)

    @staticmethod
    def _after_orchestrate(state: State) -> str:
        if state.get("end"):
            return END
        return state["to"]

    @staticmethod
    def _after_work(state: State) -> str:
        if state.get("end"):
            return END
        if state.get("waiting"):
            return "approval"
        return "act" if state.get("wishes") else "orchestrate"

    # --- Limits ------------------------------------------------------------------------

    def _timed(self, node: Callable[[State], State]) -> Any:
        def run(state: State) -> State:
            if node.__name__ not in ("ask", "approval"):  # these wait, and are not work
                why = self._limit(state)
                if why:
                    return {"end": why}
            started = time.monotonic()
            change = node(state)
            return change | {"seconds": state.get("seconds", 0) + time.monotonic() - started}

        return run

    def _limit(self, state: State) -> str | None:
        with self.session() as db:
            run = db.get_one(AgentRun, self.run_id)
            if run.status == RunStatus.cancelled:
                raise Cancelled
            if run.steps >= MOST_STEPS:
                return f"The run stopped after {MOST_STEPS} steps"
            if run.tokens >= MOST_TOKENS:
                return "The run used all the AI text it was allowed"
            if state.get("calls", 0) >= state.get("allowed", MOST_CALLS):
                return f"The run stopped after {MOST_CALLS} uses of a tool"
            if state.get("seconds", 0) >= WORKING_SECONDS:
                return f"The run stopped after {WORKING_SECONDS // 60} minutes of work"
            run.steps += 1
            db.commit()
        return None

    def _count(self, tokens: int) -> None:
        with self.session() as db:
            run = db.get_one(AgentRun, self.run_id)
            run.tokens += tokens
            db.commit()

    # --- Deciding ----------------------------------------------------------------------

    def orchestrate(self, state: State) -> State:
        with self.session() as db:
            run = db.get_one(AgentRun, self.run_id)
            facts, goal = brief(db, run, state["topics"]), run.goal
        decision = minds.decide(self.user_id, goal, facts, state["log"], self._count)
        if decision.next == Next.finish:
            return {"end": "done", "task": decision.reason.strip()[:300]}
        if decision.next == Next.ask_student:
            question = decision.question.strip()
            asked = state.get("questions", 0)
            if not question or asked >= MOST_QUESTIONS:
                note = "[rules] The student cannot be asked again. Decide without it or finish."
                return {
                    "log": [*state["log"], note],
                    "to": "orchestrate",
                    "end": self._stuck(state, note),
                }
            with self.session() as db:
                run = db.get_one(AgentRun, self.run_id)
                run.question, run.answer = question[:500], None
                db.commit()
            return {"to": "ask", "questions": asked + 1}
        return {
            "to": "specialist",
            "agent": decision.next.value,
            "task": decision.task or decision.reason,
        }

    @staticmethod
    def _stuck(state: State, note: str) -> str | None:
        """The same wrong decision twice in a row ends the run, instead of asking for ever."""
        return "The agents could not decide how to go on" if note in state["log"] else None

    def specialist(self, state: State) -> State:
        agent = Agent(state["agent"])
        with self.session() as db:
            run = db.get_one(AgentRun, self.run_id)
            facts, goal = brief(db, run, state["topics"]), run.goal
        wishes = minds.choose(
            self.user_id, agent, state["task"], goal, facts, state["log"], self._count
        )
        if not wishes:
            note = f"[{agent}] It found no tool that helps with: {plain(state['task'])}"
            return {"log": [*state["log"], note], "wishes": [], "end": self._stuck(state, note)}
        return {"wishes": [w.model_dump(mode="json") for w in wishes]}

    def ask(self, state: State) -> State:
        with self.session() as db:
            run = db.get_one(AgentRun, self.run_id)
            question, answer = run.question or "", run.answer
        if answer is None:
            interrupt("question")
            raise AssertionError("resumed without an answer")
        said = f"[student] Asked: {plain(question)} Answer: {plain(answer)}"
        return {"log": [*state["log"], said]}

    # --- Acting ------------------------------------------------------------------------

    def act(self, state: State) -> State:
        """Carry out one wish, or refuse it. Either way there is a row in the log."""
        ask, rest = Request.model_validate(state["wishes"][0]), state["wishes"][1:]
        agent, position = Agent(state["agent"]), state.get("calls", 0) + 1
        needed = ask.model_dump(mode="json", exclude={"reason", "topic_advice"})
        signature = json.dumps(needed, sort_keys=True)
        seen = dict(state.get("seen", {}))
        seen[signature] = seen.get(signature, 0) + 1
        refusal = None
        if ask.tool not in ALLOWED[agent]:
            refusal = f"The {agent.replace('_', ' ')} agent may not use this tool"
        elif seen[signature] > SAME_CALL:
            refusal = "The same request was already made twice"

        call = self._open_call(position, agent, ask)
        if call.status == CallStatus.running and not call.result.get("plan_id"):
            if refusal:
                call = self._close_call(call.id, CallStatus.refused, refusal)
            else:
                call = self._run_tool(call.id, ask, state["topics"])
        change: State = {
            "wishes": rest,
            "calls": position,
            "seen": seen,
            "log": [
                *state["log"],
                entry(agent, ask.tool, _word(call), call.summary, call.result),
            ],
        }
        if call.status == CallStatus.running:
            change["waiting"] = {"call": str(call.id), "plan": call.result["plan_id"]}
        return change

    def _open_call(self, position: int, agent: Agent, ask: Request) -> ToolCall:
        """The row exists before the work starts. A repeated step finds it."""
        with self.session() as db:
            row = db.scalar(
                select(ToolCall).where(
                    ToolCall.execution_id == self.run_id, ToolCall.position == position
                )
            )
            if row is None:
                row = ToolCall(
                    user_id=self.user_id,
                    execution_id=self.run_id,
                    position=position,
                    agent=agent,
                    tool=ask.tool,
                    input=ask.model_dump(mode="json", exclude={"tool", "reason"}),
                    reason=ask.reason.strip()[:300],
                    status=CallStatus.running,
                    result={},
                    summary="",
                    attempts=0,
                )
                db.add(row)
                db.commit()
            return row

    def _close_call(
        self, call_id: uuid.UUID, status: CallStatus, summary: str, verified: bool | None = None
    ) -> ToolCall:
        with self.session() as db:
            row = db.get_one(ToolCall, call_id)
            row.status, row.summary, row.verified = status, summary[:1000], verified
            db.commit()
            return row

    def _run_tool(self, call_id: uuid.UUID, ask: Request, topics: list[str]) -> ToolCall:
        numbered = {n: uuid.UUID(t) for n, t in enumerate(topics, 1)}
        for attempt in range(1, RETRIES + 2):
            try:
                with self.session() as db:
                    row = db.get_one(ToolCall, call_id)
                    row.attempts = attempt
                    run = db.get_one(AgentRun, self.run_id)
                    context = tools.Context(
                        db, self.user_id, run.course_id, self.run_id, call_id, numbered
                    )
                    done = tools.RUN[ask.tool](context, ask)
                    # The change and its log row are saved together, or not at all.
                    row = db.get_one(ToolCall, call_id)
                    row.attempts = attempt
                    row.summary, row.result = done.summary[:1000], done.data
                    if done.waiting_plan is None and done.check is None:
                        row.status = CallStatus.done
                    db.commit()
                    if done.waiting_plan or done.check is None:
                        return row
                return self._confirm(call_id, done)
            except (tools.ToolError, plans.CannotPlan) as problem:
                return self._close_call(call_id, CallStatus.failed, str(problem))
            except AppError as problem:
                return self._close_call(call_id, CallStatus.failed, problem.message)
            except llm.DailyLimitReached:
                return self._close_call(
                    call_id, CallStatus.failed, "Today's AI limit is used up. Try again tomorrow."
                )
            except TEMPORARY as error:
                log.warning("Tool %s failed: %s", ask.tool, type(error).__name__)
                if attempt <= RETRIES:
                    time.sleep(2 * attempt**2)
            except Exception:
                log.exception("Tool %s failed", ask.tool)
                break
        with self.session() as db:
            db.get_one(ToolCall, call_id).attempts = attempt
            db.commit()
        text = "It did not work"
        if attempt > 1:
            text += f", also not after {attempt - 1} more tries"
        return self._close_call(call_id, CallStatus.failed, f"{text}.")

    def _confirm(self, call_id: uuid.UUID, done: tools.Outcome) -> ToolCall:
        """Read the change back. What cannot be found again is reported as failed."""
        assert done.check  # noqa: S101
        with self.session() as db:
            found = done.check(db)
        if found:
            return self._close_call(call_id, CallStatus.done, done.summary, True)
        return self._close_call(
            call_id, CallStatus.failed, "The change was not found in the database afterwards", False
        )

    # --- Approval ----------------------------------------------------------------------

    def approval(self, state: State) -> State:
        """Only waits. LangGraph repeats this step from its start when the student answers."""
        waiting = state["waiting"]
        assert waiting  # noqa: S101
        with self.session() as db:
            plan = db.get_one(StudyPlan, uuid.UUID(waiting["plan"]))
            row = plans.approval_of(db, plan)
            is_open = (
                row is not None
                and not plans.expire_if_over(row, plan)
                and row.status == ApprovalStatus.pending
            )
            db.commit()
        if is_open:
            interrupt("approval")
        return {}

    def activate(self, state: State) -> State:
        waiting = state["waiting"]
        assert waiting  # noqa: S101
        call_id, plan_id = uuid.UUID(waiting["call"]), uuid.UUID(waiting["plan"])
        with self.session() as db:
            plan = db.get_one(StudyPlan, plan_id)
            row = plans.approval_of(db, plan)
            answer = row.status if row else ApprovalStatus.expired
            tasks = len(plans.tasks_of(db, plan))
            version, status = plan.version, plan.status
            if answer == ApprovalStatus.approved and status == PlanStatus.draft:
                plans.activate(db, plan)
                db.commit()
        if answer == ApprovalStatus.approved:
            text = f"You approved plan {version}. It is active, with {tasks} tasks."
            done = tools.Outcome(text, {}, tools.is_active(plan_id))
            call = self._confirm(call_id, done)
        else:
            text = f"You said no to plan {version}, so nothing changed."
            if answer != ApprovalStatus.declined:
                text = f"Plan {version} was not answered in time, so nothing changed."
            call = self._close_call(call_id, CallStatus.declined, text)
        note = entry(call.agent, call.tool, _word(call), call.summary, {})
        return {"waiting": None, "log": [*state["log"], note]}


def _word(call: ToolCall) -> str:
    return "waits for the student" if call.status == CallStatus.running else str(call.status)
