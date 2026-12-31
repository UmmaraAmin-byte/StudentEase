"""The agents. The LLM's decisions are scripted, so these tests show what the code allows, checks
and reports. How well Gemini decides is measured by evaluation/agents.py, which needs a key."""

import json
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.agents import graph, minds, runs, tools
from app.agents.minds import ALLOWED, Agent, Tool
from app.db.models import AgentRun, Approval, PlanStatus, StudyPlan, ToolCall
from app.db.session import get_engine
from app.errors import AppError
from app.platform import llm
from app.services import mastery, plans, readiness
from app.workers import tasks
from tests.conftest import Student
from tests.test_assessments import (  # noqa: F401 - fixtures
    Examiner,
    begin,
    course,
    database,
    examiner,
    play,
    put,
)

PERFORMANCE = "performance_intelligence"
STRATEGY = "learning_strategy"


def go(agent: str, task: str = "Do it") -> dict:
    return {"reason": f"Now {agent}", "next": agent, "task": task, "question": ""}


FINISH = {"reason": "All done", "next": "finish", "task": "", "question": ""}


def use(tool: str, **over: object) -> dict:
    values: dict = {"tool": tool, "reason": f"Because of {tool}", "topics": [], "query": None}
    values |= {"answer": None, "test_kind": None, "count": None, "topic_advice": []}
    return values | over


class Leader(Examiner):
    """Follows a script of decisions. A list is a specialist's wishes, a dict the next step."""

    def __init__(self) -> None:
        super().__init__()
        self.script: list = []
        self.tokens = 100

    def __call__(self, url: str, **kwargs: dict) -> httpx.Response:
        body = kwargs["json"]
        rule = body["systemInstruction"]["parts"][0]["text"]
        if not rule.startswith(("You lead", "You are the")):
            return super().__call__(url, **kwargs)
        self.requests.append((rule, body["contents"][0]["parts"][0]["text"]))
        request = httpx.Request("POST", url)
        if self.status != 200:
            return httpx.Response(self.status, request=request)
        step = self.script.pop(0) if self.script else FINISH
        assert isinstance(step, list) == rule.startswith("You are the"), step
        answer = {"requests": step} if isinstance(step, list) else step
        content = {"parts": [{"text": json.dumps(answer)}]}
        reply = {"candidates": [{"content": content}]}
        reply["usageMetadata"] = {"totalTokenCount": self.tokens}
        return httpx.Response(200, json=reply, request=request)


@pytest.fixture
def leader(monkeypatch: pytest.MonkeyPatch, examiner: Examiner) -> Leader:  # noqa: F811
    fake = Leader()
    monkeypatch.setattr(llm.httpx, "post", fake)
    monkeypatch.setattr(graph.time, "sleep", lambda _: None)
    return fake


@pytest.fixture
def ready(student: Student, course: str, leader: Leader) -> str:  # noqa: F811
    """A course with an exam in 20 days."""
    set_exam(student, course, 20)
    return course


def set_exam(student: Student, course: str, days: int, **over: object) -> None:  # noqa: F811
    at = (datetime.now(UTC) + timedelta(days=days)).isoformat()
    r = student.patch(f"courses/{course}", json={"exam_at": at} | over)
    assert r.status_code == 200, r.text


def run(student: Student, course: str, *script: object, goal: str = "Prepare me") -> dict:  # noqa: F811
    leader = llm.httpx.post
    leader.script = list(script)  # type: ignore[attr-defined]
    r = student.post(f"courses/{course}/agent-runs", json={"goal": goal})
    assert r.status_code == 202, r.text
    return student.get(f"agent-runs/{r.json()['id']}").json()


def again(student: Student, made: dict) -> dict:
    return student.get(f"agent-runs/{made['id']}").json()


def plan_of(student: Student, course: str) -> dict:  # noqa: F811
    return student.get(f"courses/{course}/plan").json()


PLANNING = (
    go(PERFORMANCE),
    [use("get_student_performance")],
    go(STRATEGY),
    [
        use(
            "create_study_plan",
            topic_advice=[{"topic": 1, "start": "practice", "advice": "Write three tests."}],
        )
    ],
)


def with_plan(student: Student, course: str) -> dict:  # noqa: F811
    made = run(student, course, *PLANNING)
    assert made["status"] == "waiting_approval", made
    approve(student, made)
    page = plan_of(student, course)
    assert page["active"], page
    return page["active"]


def approve(student: Student, made: dict, yes: bool = True) -> httpx.Response:
    return student.post(f"approvals/{made['approval']['id']}", json={"approve": yes})


# --- Workflow 1: a plan ----------------------------------------------------------------


def test_nothing_is_active_before_the_student_says_yes(student, ready) -> None:  # type: ignore[no-untyped-def]
    made = run(student, ready, *PLANNING)
    assert made["status"] == "waiting_approval"
    page = plan_of(student, ready)
    assert page["active"] is None
    assert page["proposal"]["large_because"] == ["It is your first plan for this course"]
    assert approve(student, made).status_code == 200
    made = again(student, made)
    assert made["status"] == "finished"
    assert [c["status"] for c in made["calls"]] == ["done", "done"]
    assert made["calls"][1]["verified"] is True
    page = plan_of(student, ready)
    assert page["active"]["version"] == 1 and page["proposal"] is None
    assert "You approved plan 1" in made["outcome"][-1]["text"]


def test_a_no_changes_nothing(student, ready) -> None:  # type: ignore[no-untyped-def]
    made = run(student, ready, *PLANNING)
    approve(student, made, yes=False)
    made = again(student, made)
    assert made["status"] == "finished" and made["calls"][1]["status"] == "declined"
    page = plan_of(student, ready)
    assert page["active"] is None and page["proposal"] is None
    assert made["outcome"][-1] == {
        "status": "declined",
        "text": "You said no to plan 1, so nothing changed.",
    }
    # The leader is told, so it can decide what to do with a no.
    assert "said no" in llm.httpx.post.requests[-1][1]


def test_a_task_names_its_evidence_and_the_advice(student, ready) -> None:  # type: ignore[no-untyped-def]
    test = begin(student, ready, mode="quiz", level="medium", question_count=12)
    play(student, test, [False] * 12)
    active = with_plan(student, ready)
    unit = [t for t in active["tasks"] if t["topic"] == "Unit testing"]
    assert "You got 0 of 6 answers right" in unit[0]["evidence"]
    assert "60% of the exam" in unit[0]["evidence"]
    assert unit[0]["activity"] == "practice"  # what the strategy agent chose
    assert unit[0]["advice"] == "Write three tests."
    assert all(t["evidence"] for t in active["tasks"])


def test_two_students_with_different_results_get_different_plans(student, ready) -> None:  # type: ignore[no-untyped-def]
    first = with_plan(student, ready)
    test = begin(student, ready, mode="quiz", level="medium", question_count=12)
    llm.httpx.post.script = [go(STRATEGY), [use("update_study_plan")]]
    play(student, test, [True] * 12)
    page = plan_of(student, ready)
    second = page["proposal"] or page["active"]

    def learning(plan: dict) -> int:
        some = [t for t in plan["tasks"] if t["activity"] in ("read", "practice")]
        return sum(t["minutes"] for t in some if t["topic"] == "Unit testing")

    assert learning(second) < learning(first)


def test_the_proposal_can_be_changed_before_approval(student, ready) -> None:  # type: ignore[no-untyped-def]
    made = run(student, ready, *PLANNING)
    task = plan_of(student, ready)["proposal"]["tasks"][0]
    r = student.patch(f"study-tasks/{task['id']}", json={"status": "skipped"})
    assert r.status_code == 200
    done = student.patch(f"study-tasks/{task['id']}", json={"status": "done"})
    assert done.status_code == 409  # nothing of a draft can be done
    approve(student, made)
    kept = {t["id"]: t["status"] for t in plan_of(student, ready)["active"]["tasks"]}
    assert kept[task["id"]] == "skipped"


def test_a_plan_needs_an_exam_date(student, course, leader) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    made = run(student, course, go(STRATEGY), [use("create_study_plan")])
    assert made["calls"][0]["status"] == "failed"
    assert "no exam date" in made["outcome"][0]["text"]
    assert plan_of(student, course)["active"] is None


# --- Workflow 2: new results -----------------------------------------------------------


def test_a_failed_test_changes_the_next_tasks(student, ready) -> None:  # type: ignore[no-untyped-def]
    good = begin(student, ready, mode="quiz", level="medium", question_count=12)
    play(student, good, [True] * 12)
    before = with_plan(student, ready)
    bad = begin(student, ready, mode="quiz", level="medium", question_count=12)
    llm.httpx.post.script = [
        go(PERFORMANCE),
        [use("get_student_performance")],
        go(STRATEGY),
        [use("update_study_plan", reason="Your last test was weak")],
    ]
    play(student, bad, [False] * 12)
    [newest, *_] = student.get(f"courses/{ready}/agent-runs").json()
    assert newest["trigger"] == "assessment"
    made = again(student, newest)
    if made["approval"]:
        approve(student, made)
    after = plan_of(student, ready)["active"]
    assert after["version"] == before["version"] + 1

    def learning(plan: dict) -> int:
        some = [t for t in plan["tasks"] if t["activity"] in ("read", "practice")]
        return len([t for t in some if t["status"] == "todo"])

    assert learning(after) > learning(before)
    assert plan_of(student, ready)["outdated"] is False


def test_small_new_results_start_nothing(student, ready) -> None:  # type: ignore[no-untyped-def]
    with_plan(student, ready)
    count = len(student.get(f"courses/{ready}/agent-runs").json())
    with database(student) as db:
        plan = plans.current(db, uuid.UUID(student.get("me").json()["id"]), uuid.UUID(ready))
        assert plan
        now = plans.look(db, plan.user_id, plan.course_id)
        assert not plans.changed(plan, now.facts, list(now.ranking))
        runs.after_results(db, plan.user_id, plan.course_id)
    assert len(student.get(f"courses/{ready}/agent-runs").json()) == count


# --- Which agent may do what -----------------------------------------------------------


@pytest.mark.parametrize("agent", list(Agent))
def test_an_agent_cannot_use_a_tool_outside_its_list(student, ready, agent) -> None:  # type: ignore[no-untyped-def]
    foreign = [t for t in Tool if t not in ALLOWED[agent]]
    made = run(student, ready, go(agent), [use(t) for t in foreign[:4]])
    assert [c["status"] for c in made["calls"]] == ["refused"] * len(foreign[:4])
    assert "may not use" in made["calls"][0]["summary"]
    assert plan_of(student, ready)["active"] is None


def test_every_tool_is_used_by_someone() -> None:
    assert set().union(*ALLOWED.values()) == set(Tool) == set(tools.RUN) == set(minds.ABOUT)


def test_the_llm_cannot_name_a_student_or_an_id() -> None:
    fields = {*minds.Request.model_fields, *minds.Decision.model_fields}
    assert not [f for f in fields if "id" in f.split("_") or "student" in f or "user" in f]


def test_the_llm_sees_no_id_and_no_name(student, ready) -> None:  # type: ignore[no-untyped-def]
    with_plan(student, ready)
    sent = json.dumps(llm.httpx.post.requests)
    me = student.get("me").json()
    assert me["id"] not in sent and me["email"] not in sent and me["full_name"] not in sent
    assert ready not in sent


def test_a_large_plan_cannot_be_activated_without_approval(student, ready) -> None:  # type: ignore[no-untyped-def]
    run(student, ready, *PLANNING)
    with database(student) as db:
        plan = db.scalars(select(StudyPlan)).one()
        with pytest.raises(AppError, match="approved"):
            plans.activate(db, plan)
        assert plan.status == PlanStatus.draft


# --- What is reported ------------------------------------------------------------------


def broken(*_: object) -> None:
    raise OperationalError("SELECT 1", {}, Exception("gone"))


NEEDS: dict[Tool, dict] = {
    Tool.search_academic_sources: {"query": "testing"},
    Tool.schedule_revision: {"topics": [1]},
    Tool.generate_assessment: {"test_kind": "quiz", "count": 3},
    Tool.evaluate_student_answer: {"answer": 1},
    Tool.record_assessment_result: {"answer": 1},
}


@pytest.fixture
def waiting_answer(student, ready, leader) -> None:  # type: ignore[no-untyped-def]
    """A short answer that could not be marked, because the AI was not available."""
    test = begin(student, ready, mode="mock", types=["short"], minutes=5)
    put(student, test, test["questions"][0], "good good", 1000)
    leader.status = 503
    student.post(f"assessments/{test['id']}/submit")
    leader.status = 200


@pytest.mark.parametrize("tool", list(Tool))
def test_each_tool_works_again_after_one_failure(  # type: ignore[no-untyped-def]
    student, ready, waiting_answer, monkeypatch, tool
) -> None:
    if tool in (Tool.update_study_plan, Tool.schedule_revision, Tool.verify_task_completion):
        with_plan(student, ready)
    if tool == Tool.predict_topic_mastery:
        play(student, begin(student, ready, mode="quiz", question_count=3), [True] * 3)
    agent = next(a for a in Agent if tool in ALLOWED[a])
    wishes = [use(tool, **NEEDS.get(tool, {}))]
    if tool == Tool.record_assessment_result:
        wishes.insert(0, use(Tool.evaluate_student_answer, answer=1))
    real, tries = tools.RUN[tool], []

    def fail_once(*args: object) -> tools.Outcome:
        tries.append(1)
        if len(tries) == 1:
            broken()
        return real(*args)  # type: ignore[arg-type]

    monkeypatch.setitem(tools.RUN, tool, fail_once)
    made = run(student, ready, go(agent), wishes)
    if made["approval"]:
        approve(student, made)
        made = again(student, made)
    call = made["calls"][-1]
    assert (call["status"], call["attempts"], len(tries)) == ("done", 2, 2), call
    assert made["status"] == "finished"


def test_a_tool_that_keeps_failing_is_reported_and_the_run_goes_on(  # type: ignore[no-untyped-def]
    student, ready, monkeypatch
) -> None:
    monkeypatch.setitem(tools.RUN, Tool.get_student_performance, broken)
    made = run(
        student, ready,
        go(PERFORMANCE), [use("get_student_performance")],
        go("material_intelligence"), [use("get_course_materials")],
    )  # fmt: skip
    first, second = made["calls"]
    assert (first["status"], first["attempts"]) == ("failed", 3)
    assert second["status"] == "done" and made["status"] == "finished"
    assert made["outcome"][0]["status"] == "failed"
    assert "failed" in llm.httpx.post.requests[2][1]


def test_a_write_that_did_not_happen_is_reported_as_failed(student, ready, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    made = run(student, ready, *PLANNING)
    monkeypatch.setattr(plans, "activate", lambda *_: None)
    approve(student, made)
    made = again(student, made)
    assert (made["calls"][1]["status"], made["calls"][1]["verified"]) == ("failed", False)
    assert "not found in the database" in made["outcome"][-1]["text"]
    assert plan_of(student, ready)["active"] is None


def test_a_change_and_its_log_are_saved_together(student, ready, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """A tool that fails halfway leaves nothing behind."""
    real = plans.ask_approval

    def late_failure(db, plan):  # type: ignore[no-untyped-def]
        real(db, plan)
        raise RuntimeError

    monkeypatch.setattr(plans, "ask_approval", late_failure)
    made = run(student, ready, go(STRATEGY), [use("create_study_plan")])
    assert made["calls"][0]["status"] == "failed"
    with database(student) as db:
        assert db.scalars(select(StudyPlan)).all() == []
        assert db.scalars(select(Approval)).all() == []


def test_the_final_message_is_only_what_the_log_says(student, ready, leader) -> None:  # type: ignore[no-untyped-def]
    lie = FINISH | {"reason": "I created a perfect plan and you are 100% ready"}
    made = run(student, ready, go(PERFORMANCE), [use("get_student_performance")], lie)
    logged = {(c["status"], c["summary"]) for c in made["calls"]}
    assert {(o["status"], o["text"]) for o in made["outcome"]} <= logged
    assert "100%" not in json.dumps(made["outcome"]) and made["note"] is None


def test_every_step_has_a_reason_and_a_row(student, ready) -> None:  # type: ignore[no-untyped-def]
    active = with_plan(student, ready)
    [made] = student.get(f"courses/{ready}/agent-runs").json()
    made = again(student, made)
    assert [c["position"] for c in made["calls"]] == [1, 2]
    assert [c["reason"] for c in made["calls"]] == [
        "Because of get_student_performance",
        "Because of create_study_plan",
    ]
    with database(student) as db:
        rows = db.scalars(select(ToolCall).order_by(ToolCall.position)).all()
        assert [r.tool for r in rows] == ["get_student_performance", "create_study_plan"]
        assert db.get(StudyPlan, uuid.UUID(active["id"])).execution_id == rows[0].execution_id
        assert db.scalars(select(AgentRun)).one().tokens == 500


# --- Limits ----------------------------------------------------------------------------


def test_the_same_request_is_refused_the_third_time(student, ready) -> None:  # type: ignore[no-untyped-def]
    same = [go(PERFORMANCE), [use("get_student_performance")]]
    made = run(student, ready, *same * 4)
    assert [c["status"] for c in made["calls"]] == ["done", "done", "refused", "refused"]


def test_an_endless_loop_is_stopped_and_can_go_on(student, ready, leader) -> None:  # type: ignore[no-untyped-def]
    words = iter(range(1000))

    def loop() -> list:
        return [
            go("material_intelligence"),
            [use("search_academic_sources", query=f"q{next(words)}")],
        ]

    made = run(student, ready, *[x for _ in range(40) for x in loop()])
    assert made["status"] == "stopped" and "40 steps" in made["note"]
    calls = len(made["calls"])
    leader.script = [go(PERFORMANCE), [use("get_student_performance")]]
    r = student.post(f"agent-runs/{made['id']}/resume")
    assert r.status_code == 200
    made = again(student, made)
    assert made["status"] == "finished" and len(made["calls"]) > calls
    positions = [c["position"] for c in made["calls"]]
    assert positions == sorted(set(positions))


@pytest.mark.parametrize(
    "limit,value,words",
    [
        ("MOST_CALLS", 2, "2 uses of a tool"),
        ("MOST_TOKENS", 250, "AI text"),
        ("WORKING_SECONDS", 0, "minutes of work"),
    ],
)
def test_the_other_limits_stop_a_run(student, ready, monkeypatch, limit, value, words) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(graph, limit, value)
    same = [
        go("material_intelligence"),
        [use("get_course_materials"), use("search_academic_sources", query="x")],
    ]
    made = run(student, ready, *same * 3)
    assert made["status"] == "stopped" and words in made["note"]


def test_a_leader_without_a_plan_ends(student, ready) -> None:  # type: ignore[no-untyped-def]
    silent = go("ask_student")  # asks, but without a question
    made = run(student, ready, *[silent] * 30)
    assert made["status"] == "stopped" and "could not decide" in made["note"]
    made = run(student, ready, *[go(PERFORMANCE), []] * 20)
    assert made["status"] == "stopped" and "could not decide" in made["note"]


# --- Waiting, and going on after a restart ---------------------------------------------


def test_a_question_waits_for_the_answer(student, ready, leader) -> None:  # type: ignore[no-untyped-def]
    ask = {"reason": "Not clear", "next": "ask_student", "task": "", "question": "Which chapter?"}
    made = run(student, ready, ask, go(PERFORMANCE), [use("get_student_performance")])
    assert (made["status"], made["question"]) == ("waiting_student", "Which chapter?")
    assert made["calls"] == []
    r = student.post(f"agent-runs/{made['id']}/reply", json={"text": "Chapter two"})
    assert r.status_code == 200
    made = again(student, made)
    assert made["status"] == "finished" and len(made["calls"]) == 1
    assert "Chapter two" in leader.requests[-1][1]
    assert student.post(f"agent-runs/{made['id']}/reply", json={"text": "x"}).status_code == 409


class Crash(BaseException):
    """Stands for a worker that is killed: no code of ours can catch it."""


@pytest.mark.parametrize("where", ["before", "after"])
def test_a_run_goes_on_after_the_worker_dies(student, ready, monkeypatch, where) -> None:  # type: ignore[no-untyped-def]
    """Dies in the second tool. The first is not repeated, and the second happens once."""
    real, seen = tools.RUN[Tool.generate_assessment], []
    first: list[int] = []
    look = tools.RUN[Tool.search_academic_sources]

    def dies(*args) -> tools.Outcome:  # type: ignore[no-untyped-def]
        seen.append(1)
        if len(seen) == 1:
            if where == "after":
                real(*args)
            raise Crash
        return real(*args)

    def counted(*args) -> tools.Outcome:  # type: ignore[no-untyped-def]
        first.append(1)
        return look(*args)

    monkeypatch.setitem(tools.RUN, Tool.generate_assessment, dies)
    monkeypatch.setitem(tools.RUN, Tool.search_academic_sources, counted)
    wishes = [use("search_academic_sources", query="unit"), use("generate_assessment", count=3)]
    with pytest.raises(Crash):
        run(student, ready, go("assessment"), wishes)
    [made] = student.get(f"courses/{ready}/agent-runs").json()
    assert made["status"] == "running"
    # The queue gives the job of a dead worker to another one.
    tasks.run_agents.delay(student.get("me").json()["id"], made["id"])
    made = again(student, made)
    assert made["status"] == "finished"
    assert [c["status"] for c in made["calls"]] == ["done", "done"]
    assert len(first) == 1 and len(seen) == 2
    assert len(student.get(f"courses/{ready}/assessments").json()) == 1


def test_the_same_job_twice_does_nothing(student, ready) -> None:  # type: ignore[no-untyped-def]
    made = run(student, ready, *PLANNING)
    tasks.run_agents.delay(student.get("me").json()["id"], made["id"])
    assert again(student, made) == made
    approve(student, made)
    made = again(student, made)
    tasks.run_agents.delay(student.get("me").json()["id"], made["id"])
    assert again(student, made) == made


def test_a_failure_of_the_ai_can_be_resumed(student, ready, leader) -> None:  # type: ignore[no-untyped-def]
    leader.status = 503
    made = run(student, ready)
    assert made["status"] == "failed" and "busy" in made["note"]
    leader.status = 200
    leader.script = [go(PERFORMANCE), [use("get_student_performance")]]
    student.post(f"agent-runs/{made['id']}/resume")
    assert again(student, made)["status"] == "finished"


def test_a_cancelled_run_leaves_no_open_proposal(student, ready) -> None:  # type: ignore[no-untyped-def]
    made = run(student, ready, *PLANNING)
    assert student.post(f"agent-runs/{made['id']}/cancel").json()["status"] == "cancelled"
    assert approve(student, made).status_code == 409
    page = plan_of(student, ready)
    assert page["active"] is None and page["proposal"] is None


def test_a_late_answer_changes_nothing(student, ready) -> None:  # type: ignore[no-untyped-def]
    made = run(student, ready, *PLANNING)
    with database(student) as db:
        db.execute(update(Approval).values(expires_at=datetime.now(UTC) - timedelta(minutes=1)))
        db.commit()
    assert approve(student, made).status_code == 409
    assert plan_of(student, ready)["active"] is None


def test_the_state_is_deleted_when_a_run_is_over(student, ready) -> None:  # type: ignore[no-untyped-def]
    made = run(student, ready, *PLANNING)
    count = text("SELECT count(*) FROM checkpoints WHERE thread_id = :id")
    with Session(get_engine()) as db:
        assert db.scalar(count, {"id": made["id"]})
    approve(student, made)
    with Session(get_engine()) as db:
        assert db.scalar(count, {"id": made["id"]}) == 0


# --- Single tools ----------------------------------------------------------------------


def test_marks_come_from_the_log_and_never_from_the_llm(student, ready, waiting_answer) -> None:  # type: ignore[no-untyped-def]
    made = run(student, ready, go("assessment"), [use("record_assessment_result", answer=1)])
    assert made["calls"][0]["status"] == "failed"
    both = [use("evaluate_student_answer", answer=1), use("record_assessment_result", answer=1)]
    made = run(student, ready, go("assessment"), both)
    assert [c["status"] for c in made["calls"]] == ["done", "done"]
    [test] = student.get(f"courses/{ready}/assessments").json()
    assert (test["stage"], test["marks"]) == ("finished", 2)


def test_a_topic_number_that_does_not_exist_is_refused(student, ready) -> None:  # type: ignore[no-untyped-def]
    made = run(student, ready, go("assessment"), [use("generate_assessment", topics=[99])])
    assert "no topic number 99" in made["calls"][0]["summary"]


def test_a_second_first_plan_is_refused(student, ready) -> None:  # type: ignore[no-untyped-def]
    with_plan(student, ready)
    made = run(student, ready, go(STRATEGY), [use("create_study_plan")])
    assert "There is a plan already" in made["calls"][0]["summary"]


def test_two_runs_at_once_are_refused(student, ready) -> None:  # type: ignore[no-untyped-def]
    made = run(student, ready, *PLANNING)
    with database(student) as db:
        db.execute(update(AgentRun).values(status="running"))
        db.commit()
    r = student.post(f"courses/{ready}/agent-runs", json={"goal": "x"})
    assert r.status_code == 409 and made


def test_agents_need_permission(student, ready) -> None:  # type: ignore[no-untyped-def]
    student.put(
        "me/consents",
        json=dict.fromkeys(("handwriting_llm", "model_training", "course_llm"), False),
    )
    r = student.post(f"courses/{ready}/agent-runs", json={"goal": "x"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "consent_needed"


def test_readiness_by_hand(student, ready) -> None:  # type: ignore[no-untyped-def]
    test = begin(student, ready, mode="quiz", level="medium", question_count=12)
    llm.httpx.post.script = []
    play(student, test, [True] * 12)
    with database(student) as db:
        user = uuid.UUID(student.get("me").json()["id"])
        report = readiness.calculate(mastery.read(db, user, uuid.UUID(ready)))
    # 6 of 6 right on two topics: (6 + 1) / (6 + 2). They have 75 and 25 of the 125 points that
    # the three topics have together.
    assert report and report.coverage == pytest.approx(100 / 125)
    assert report.score == pytest.approx(100 * 7 / 8)
    assert [t.name for t in report.missing] == ["Empty"]


def test_too_few_answers_give_a_range_only(student, ready) -> None:  # type: ignore[no-untyped-def]
    out = student.get(f"courses/{ready}/readiness").json()
    assert out["score"] is None and (out["low"], out["high"]) == (0, 100)
    assert out["missing"][0] == "Unit testing"


@pytest.mark.parametrize("what", ["course", "semester"])
def test_deleting_a_course_deletes_the_state_of_its_runs(student, ready, what) -> None:  # type: ignore[no-untyped-def]
    made = run(student, ready, *PLANNING)
    semester = student.get("semesters").json()["items"][0]["id"]
    path = f"courses/{ready}" if what == "course" else f"semesters/{semester}"
    assert student.delete(path).status_code == 204
    with Session(get_engine()) as db:
        for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
            count = text(f"SELECT count(*) FROM {table} WHERE thread_id = :id")
            assert db.scalar(count, {"id": made["id"]}) == 0


def test_the_evaluation_expects_only_what_is_allowed() -> None:
    """The 40 situations of the evaluation agree with the lists of tools."""
    from evaluation.agents import SITUATIONS

    assert len(SITUATIONS) == 40
    for case in SITUATIONS:
        agents = [Agent(n) for n in case.next if n in list(Agent)]
        allowed = set().union(*(ALLOWED[a] for a in agents))
        assert case.tools <= allowed, case.goal
        assert bool(case.tools) == bool(agents), case.goal
        assert all(case.tools & ALLOWED[a] for a in agents), case.goal


def test_deleting_a_course_during_a_run_leaves_nothing(student, ready, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    real = tools.RUN[Tool.search_academic_sources]
    seen: list[str] = []

    def deleted_meanwhile(context: tools.Context, ask: minds.Request) -> tools.Outcome:
        done = real(context, ask)
        context.db.rollback()
        seen.append(str(context.run_id))
        assert student.delete(f"courses/{ready}").status_code == 204
        return done

    monkeypatch.setitem(tools.RUN, Tool.search_academic_sources, deleted_meanwhile)
    llm.httpx.post.script = [
        go("material_intelligence"),
        [use("search_academic_sources", query="unit")],
    ]
    student.post(f"courses/{ready}/agent-runs", json={"goal": "x"})
    with Session(get_engine()) as db:
        for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
            count = text(f"SELECT count(*) FROM {table} WHERE thread_id = :id")
            assert db.scalar(count, {"id": seen[0]}) == 0
