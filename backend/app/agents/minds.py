"""What the LLM decides: which specialist works next, and which tools it uses.

These functions only propose. `graph.py` checks every proposal against the rules.
"""

import enum
import uuid
from collections.abc import Callable, Sequence

from pydantic import BaseModel, Field

from app.db.models import Activity
from app.platform import llm
from app.services.passages import plain

MOST_CALLS = 4


class Agent(enum.StrEnum):
    material_intelligence = "material_intelligence"
    knowledge_mapping = "knowledge_mapping"
    learning_strategy = "learning_strategy"
    assessment = "assessment"
    performance_intelligence = "performance_intelligence"
    verification = "verification"


class Tool(enum.StrEnum):
    get_course_materials = "get_course_materials"
    search_academic_sources = "search_academic_sources"
    get_course_syllabus = "get_course_syllabus"
    get_student_performance = "get_student_performance"
    predict_topic_mastery = "predict_topic_mastery"
    generate_assessment = "generate_assessment"
    evaluate_student_answer = "evaluate_student_answer"
    record_assessment_result = "record_assessment_result"
    create_study_plan = "create_study_plan"
    update_study_plan = "update_study_plan"
    schedule_revision = "schedule_revision"
    verify_task_completion = "verify_task_completion"
    generate_readiness_report = "generate_readiness_report"


T, A = Tool, Agent
ALLOWED: dict[Agent, frozenset[Tool]] = {
    A.material_intelligence: frozenset({T.get_course_materials, T.search_academic_sources}),
    A.knowledge_mapping: frozenset(
        {T.get_course_materials, T.search_academic_sources, T.get_course_syllabus}
    ),
    A.learning_strategy: frozenset(
        {
            T.get_course_syllabus,
            T.get_student_performance,
            T.create_study_plan,
            T.update_study_plan,
            T.schedule_revision,
        }
    ),
    A.assessment: frozenset(
        {
            T.search_academic_sources,
            T.generate_assessment,
            T.evaluate_student_answer,
            T.record_assessment_result,
        }
    ),
    A.performance_intelligence: frozenset(
        {T.get_student_performance, T.predict_topic_mastery, T.generate_readiness_report}
    ),
    A.verification: frozenset({T.search_academic_sources, T.verify_task_completion}),
}

ABOUT: dict[Tool, str] = {
    T.get_course_materials: "List the uploaded documents and the topics without material.",
    T.search_academic_sources: "Find passages in the documents. Needs `query`.",
    T.get_course_syllabus: "Read the topics, their share of the exam and the learning order.",
    T.get_student_performance: "Read test results, mistakes, topic priorities and the state of the "
    "study plan and of unmarked answers.",
    T.predict_topic_mastery: "Ask the trained model for a new estimate of every topic.",
    T.generate_assessment: "Prepare a practice test. The student starts it. Needs `test_kind`. "
    "`topics` and `count` are for a quiz.",
    T.evaluate_student_answer: "Estimate the marks of one written answer that is not marked yet. "
    "Needs `answer`, a number from get_student_performance. It saves nothing.",
    T.record_assessment_result: "Save the marks that evaluate_student_answer just gave. Needs the "
    "same `answer`.",
    T.create_study_plan: "Make the first study plan. The code ranks the topics and finds the days. "
    "In `topic_advice` choose for the most important topics how to start (read for a topic that is "
    "new or weak, practice for one that is half known) and give one sentence of advice.",
    T.update_study_plan: "Make a new version of the existing plan from the newest results. Takes "
    "`topic_advice` too.",
    T.schedule_revision: "Start the revision days of the given `topics` again from today.",
    T.verify_task_completion: "Check which finished tasks are supported by new answers.",
    T.generate_readiness_report: "Calculate how ready the student is, with a range.",
}


class Next(enum.StrEnum):
    material_intelligence = "material_intelligence"
    knowledge_mapping = "knowledge_mapping"
    learning_strategy = "learning_strategy"
    assessment = "assessment"
    performance_intelligence = "performance_intelligence"
    verification = "verification"
    ask_student = "ask_student"
    finish = "finish"


class Decision(BaseModel):
    reason: str = Field(description="One short sentence for the student: why this comes next")
    next: Next
    task: str = Field(description="What the specialist should achieve. Empty otherwise.")
    question: str = Field(description="Only for ask_student: one clear question. Empty otherwise.")


class TopicAdvice(BaseModel):
    topic: int
    start: Activity = Field(description="read or practice")
    advice: str = Field(description="One sentence on how to study this topic")


class TestKind(enum.StrEnum):
    quiz = "quiz"
    diagnostic = "diagnostic"


class Request(BaseModel):
    """One wish to use a tool. A tool reads only the fields that it needs."""

    tool: Tool
    reason: str = Field(description="One short sentence for the student: why this helps")
    topics: list[int] = Field(description="Topic numbers. Empty if they do not matter.")
    query: str | None
    answer: int | None
    test_kind: TestKind | None
    count: int | None = Field(description="Questions in a quiz, 3 to 20")
    topic_advice: list[TopicAdvice]


class Requests(BaseModel):
    requests: list[Request]


_ORCHESTRATOR = """You lead a team that helps a student prepare for one exam. You get the goal of
the student, facts about the course, and the log of what was done so far. Decide what comes next.

The team:
material_intelligence: which documents exist, what they say, which topics they do not cover.
knowledge_mapping: topics, exam shares, learning order, and which passages explain a topic.
performance_intelligence: what the student knows, test results, new estimates, readiness.
learning_strategy: creates or updates the study plan and the revision days.
assessment: prepares practice tests, and marks written answers that are not marked yet.
verification: checks if finished tasks are supported by answers, and claims by the documents.

How to decide:
- Do only what the goal needs. A question needs one specialist. A plan needs several.
- Before a plan is made or updated, performance_intelligence must have worked in this run.
- A plan exists already: update it. Never create a second one.
- A step failed: try another way once, or go on without it. Do not repeat what was refused.
- The student declined a proposal: do not propose the same again. Finish.
- ask_student only for something that the facts and the tools cannot answer and that changes what
  you do next.
- finish as soon as the goal is reached, when nothing more can be done, or when the goal has
  nothing to do with preparing for this course.
Judge only by the log. Something is done only if the log says that it is done."""

_SPECIALIST = """You are the {agent} specialist in a team that helps a student prepare for an exam.
You get a task from the leader of the team, the goal of the student, facts, and the log so far.
Choose the tools that solve the task, in the order in which they should run, at most {most}.
Use as few as possible. Do not use a tool again if the log already holds its result.
Name topics by their number from the facts. Return no tool if none can help.

Your tools:
{tools}"""


def _material(goal: str, facts: str, log: Sequence[str], task: str = "") -> str:
    parts = [f"<goal>{plain(goal)}</goal>"]
    if task:
        parts.append(f"<task>{plain(task)}</task>")
    parts.append(f"<facts>\n{facts}\n</facts>")
    entries = "\n".join(log) or "Nothing was done yet."
    return "\n".join([*parts, f"<log>\n{entries}\n</log>"])


Count = Callable[[int], None]


def decide(user_id: uuid.UUID, goal: str, facts: str, log: Sequence[str], count: Count) -> Decision:
    return llm.ask(user_id, _ORCHESTRATOR, _material(goal, facts, log), Decision, on_tokens=count)


def choose(
    user_id: uuid.UUID,
    agent: Agent,
    task: str,
    goal: str,
    facts: str,
    log: Sequence[str],
    count: Count,
) -> list[Request]:
    tools = "\n".join(f"{t}: {ABOUT[t]}" for t in Tool if t in ALLOWED[agent])
    rules = _SPECIALIST.format(agent=agent.replace("_", " "), tools=tools, most=MOST_CALLS)
    reply = llm.ask(user_id, rules, _material(goal, facts, log, task), Requests, on_tokens=count)
    return reply.requests[:MOST_CALLS]
