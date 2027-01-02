"""No student can reach another student's records, through the API or in the database."""

import re
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

from app.db.models import (
    AgentRun,
    Answer,
    Approval,
    Assessment,
    AssessmentItem,
    Assignment,
    AssignmentPart,
    AssignmentSource,
    AssignmentTemplate,
    CardState,
    Chunk,
    Citation,
    Conversation,
    Course,
    CourseMap,
    CourseMarks,
    GradeReview,
    GradingRules,
    Mastery,
    MasteryHistory,
    Material,
    Message,
    ModelVersion,
    Notification,
    Page,
    Question,
    Readiness,
    Semester,
    StudyPlan,
    StudyTask,
    ToolCall,
    Topic,
    TopicConflict,
    TopicRelationship,
    TopicSource,
    UploadBatch,
)
from app.db.session import act_as, get_engine
from app.main import app
from tests.conftest import Student

PUBLIC = {
    ("POST", "/api/v1/auth/register"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/refresh"),
    ("POST", "/api/v1/auth/logout"),
    ("GET", "/api/v1/health"),
    ("GET", "/api/v1/site"),
    # Each needs a token from an email. Tested in test_launch.py.
    ("POST", "/api/v1/auth/forgot"),
    ("POST", "/api/v1/auth/reset"),
    ("POST", "/api/v1/auth/confirm"),
    # Safepay signs its messages. Tested in test_launch.py.
    ("POST", "/api/v1/payments/safepay"),
    # The signed token in the address is the permission. Tested in test_materials.py.
    ("GET", "/api/v1/files/{token}"),
}
OPERATIONS = [
    (method.upper(), path) for path, methods in app.openapi()["paths"].items() for method in methods
]


@pytest.mark.parametrize("method,path", [o for o in OPERATIONS if o not in PUBLIC])
def test_every_private_endpoint_needs_a_login(visitor: Student, method: str, path: str) -> None:
    path = path.replace("{number}", "1")
    path = re.sub(r"{\w+}", str(uuid.uuid4()), path)
    assert visitor.request(method, f"https://testserver{path}", json={}).status_code == 401


@pytest.fixture
def pair(new_student):  # type: ignore[no-untyped-def]
    owner, stranger = new_student(), new_student()
    semester = owner.semester()
    course = owner.course(semester["id"])
    owner.batch = owner.upload(course["id"], ("notes.txt", b"Private notes about testing."))[0]
    ids = uuid.UUID(owner.get("me").json()["id"]), uuid.UUID(course["id"])
    owner.map = add_map(*ids)
    owner.map |= add_test_and_chat(*ids, owner.map["topic_id"])
    owner.map |= add_plan_and_run(*ids, owner.map["topic_id"])
    owner.map |= add_assignment(owner, *ids)
    grading = owner.get("me/grading").json()
    del grading["saved"]
    assert owner.put("me/grading", json=grading).status_code == 200
    marks = owner.get(f"courses/{course['id']}/marks").json()
    del marks["saved"], marks["course_id"]
    assert owner.put(f"courses/{course['id']}/marks", json=marks).status_code == 200
    return owner, stranger, semester, course


def add_map(user_id: uuid.UUID, course_id: uuid.UUID) -> dict[str, uuid.UUID]:
    """One row in every table of the topic map."""
    with Session(get_engine()) as db:
        act_as(db, user_id)
        chunk = db.scalars(select(Chunk.id)).one()
        base = {"user_id": user_id, "course_id": course_id}
        db.add(CourseMap(**base, status="ready"))
        topics = [
            Topic(**base, name=n, found_as=n, position=i, in_syllabus=True)
            for i, n in enumerate("AB")
        ]
        db.add_all(topics)
        db.flush()
        a, b = (t.id for t in topics)
        link = TopicRelationship(
            user_id=user_id, from_topic=a, to_topic=b, status="inferred", reason="r"
        )
        quotes = {"quote_a": "x", "quote_b": "y", "explanation": "z"}
        conflict = TopicConflict(
            user_id=user_id, topic_id=a, chunk_a=chunk, chunk_b=chunk, **quotes
        )
        source = TopicSource(user_id=user_id, topic_id=a, chunk_id=chunk, concept="c", quote="q")
        model = ModelVersion(name="m", fingerprint=str(user_id), metrics={})
        db.add(model)
        db.flush()
        guess = {"probability": 0.5, "low": 0.4, "high": 0.6, "answers_used": 1}
        guess |= {"user_id": user_id, "topic_id": a, "model_id": model.id}
        guess |= {"predicted_at": datetime.now(UTC)}
        db.add_all([link, conflict, source, Mastery(**guess), MasteryHistory(**guess)])
        db.flush()
        ids = {"topic_id": a, "link_id": link.id, "conflict_id": conflict.id}
        db.commit()
        return ids


def add_test_and_chat(
    user_id: uuid.UUID, course_id: uuid.UUID, topic_id: uuid.UUID
) -> dict[str, uuid.UUID]:
    """One finished exam with one challenged answer, and one conversation."""
    base = {"user_id": user_id}
    with Session(get_engine()) as db:
        act_as(db, user_id)
        page = db.scalars(select(Page)).one()
        source = {"material_id": page.material_id, "page_no": 1, "page_label": "Part 1"}
        test = Assessment(
            **base, course_id=course_id, mode="mock", stage="finished", types=["short"],
            topic_ids=[str(topic_id)], question_count=1, minutes=5,
        )  # fmt: skip
        question = Question(
            **base, **source, course_id=course_id, topic_id=topic_id, type="short", level="easy",
            body="Why?", rubric=["a", "b"], explanation="So", max_marks=2, quote="q", llm_model="m",
        )  # fmt: skip
        chat = Conversation(**base, course_id=course_id, title="T", depth="simple")
        db.add_all([test, question, chat])
        db.flush()
        item = AssessmentItem(**base, assessment_id=test.id, question_id=question.id, position=1)
        message = Message(
            **base, conversation_id=chat.id, position=1, speaker="assistant", paragraphs=["p"]
        )
        db.add_all([item, message])
        db.flush()
        answer = Answer(**base, item_id=item.id, text="x", response_ms=1, marks=1, marked_by="ai")
        db.add_all(
            [answer, Citation(**base, **source, message_id=message.id, paragraph=0, quote="q")]
        )
        db.flush()
        db.add(GradeReview(**base, answer_id=answer.id, reason="r", old_marks=0, new_marks=1))
        db.add(
            CardState(
                **base, course_id=course_id, question_id=question.id, step=0, due_on=date.today()
            )
        )
        ids = {
            "assessment_id": test.id,
            "item_id": item.id,
            "answer_id": answer.id,
            "conversation_id": chat.id,
        }
        db.commit()
        return ids


def add_plan_and_run(
    user_id: uuid.UUID, course_id: uuid.UUID, topic_id: uuid.UUID
) -> dict[str, uuid.UUID]:
    """A run that waits for an answer to its plan."""
    base = {"user_id": user_id}
    day = datetime.now(UTC)
    with Session(get_engine()) as db:
        act_as(db, user_id)
        run = AgentRun(
            **base, course_id=course_id, goal="G", trigger="student", status="waiting_approval",
            steps=1, tokens=1, outcome=[],
        )  # fmt: skip
        db.add(run)
        db.flush()
        plan = StudyPlan(
            **base, course_id=course_id, version=1, status="draft", reason="r",
            execution_id=run.id, exam_on=day.date(), daily_minutes=60, goal=0.7, mastery={},
            ranking=[], large_because=["first"],
        )  # fmt: skip
        db.add(plan)
        db.flush()
        task = StudyTask(
            **base, plan_id=plan.id, topic_id=topic_id, activity="read", due_on=day.date(),
            minutes=30, status="todo", evidence="e",
        )  # fmt: skip
        approval = Approval(
            **base, plan_id=plan.id, execution_id=run.id, status="pending",
            expires_at=day + timedelta(days=1),
        )  # fmt: skip
        notice = Notification(
            **base, course_id=course_id, type="approval", key="k", body="b", path="/"
        )
        call = ToolCall(
            **base, execution_id=run.id, position=1, agent="a", tool="t", input={}, reason="r",
            status="running", summary="s", result={}, attempts=1,
        )  # fmt: skip
        score = Readiness(
            **base, course_id=course_id, low=0, high=100, coverage=0, formula_version=1
        )
        db.add_all([task, approval, notice, call, score])
        db.flush()
        ids = {
            "run_id": run.id,
            "task_id": task.id,
            "approval_id": approval.id,
            "notice_id": notice.id,
        }
        db.commit()
        return ids


def add_assignment(
    owner: Student, user_id: uuid.UUID, course_id: uuid.UUID
) -> dict[str, uuid.UUID]:
    """A finished draft with one source."""
    made = owner.post("assignment-templates/starter", json={"kind": "assignment"})
    template = uuid.UUID(made.json()["id"])
    base = {"user_id": user_id}
    with Session(get_engine()) as db:
        act_as(db, user_id)
        row = Assignment(
            **base, course_id=course_id, template_id=template, title="T", brief="b", stage="ready"
        )
        db.add(row)
        db.flush()
        part = AssignmentPart(
            **base, assignment_id=row.id, position=1, heading="Q", text="x [1]", before="y"
        )
        source = AssignmentSource(
            **base, assignment_id=row.id, number=1, material_id=db.scalars(select(Material.id)).one(),
            page_no=1, page_label="Part 1", quote="q",
        )  # fmt: skip
        db.add_all([part, source])
        db.flush()
        ids = {"template_id": template, "assignment_id": row.id, "part_id": part.id}
        db.commit()
        return ids


ASSIGNMENT_TABLES = (AssignmentTemplate, Assignment, AssignmentPart, AssignmentSource)
MARK_TABLES = (GradingRules, CourseMarks)
PLAN_TABLES = (AgentRun, ToolCall, StudyPlan, StudyTask, Approval, Notification, Readiness)
MAP_TABLES = (
    CourseMap,
    TopicSource,
    TopicRelationship,
    TopicConflict,
    Mastery,
    MasteryHistory,
)
TEST_TABLES = (Assessment, AssessmentItem, Question, Answer, GradeReview, CardState)
CHAT_TABLES = (Conversation, Message, Citation)
FILE = object()  # send a file instead of JSON

# Every endpoint with an ID in its path must be listed here, or the test below fails.
CHANGES = {
    ("PATCH", "/api/v1/semesters/{semester_id}"): {"name": "Taken"},
    ("DELETE", "/api/v1/semesters/{semester_id}"): None,
    ("GET", "/api/v1/courses/{course_id}"): None,
    ("PATCH", "/api/v1/courses/{course_id}"): {"title": "Taken"},
    ("DELETE", "/api/v1/courses/{course_id}"): None,
    ("POST", "/api/v1/courses/{course_id}/uploads"): FILE,
    ("GET", "/api/v1/courses/{course_id}/materials"): None,
    ("GET", "/api/v1/courses/{course_id}/search"): None,
    ("GET", "/api/v1/uploads/{batch_id}"): None,
    ("GET", "/api/v1/materials/{material_id}"): None,
    ("PATCH", "/api/v1/materials/{material_id}"): {"category": "other"},
    ("DELETE", "/api/v1/materials/{material_id}"): None,
    ("PUT", "/api/v1/materials/{material_id}/file"): FILE,
    ("POST", "/api/v1/materials/{material_id}/retry"): None,
    ("POST", "/api/v1/materials/{material_id}/link"): None,
    ("GET", "/api/v1/materials/{material_id}/pages/{number}"): None,
    ("PATCH", "/api/v1/materials/{material_id}/pages/{number}"): {"text": "Taken"},
    ("POST", "/api/v1/courses/{course_id}/map/build"): None,
    ("GET", "/api/v1/courses/{course_id}/map"): None,
    ("POST", "/api/v1/courses/{course_id}/topics"): {"name": "Taken"},
    ("PATCH", "/api/v1/topics/{topic_id}"): {"name": "Taken"},
    ("DELETE", "/api/v1/topics/{topic_id}"): None,
    ("PATCH", "/api/v1/topic-relationships/{link_id}"): {"agrees": False},
    ("DELETE", "/api/v1/topic-conflicts/{conflict_id}"): None,
    ("GET", "/api/v1/courses/{course_id}/conversations"): None,
    ("POST", "/api/v1/courses/{course_id}/conversations"): {},
    ("PATCH", "/api/v1/conversations/{conversation_id}"): {"depth": "advanced"},
    ("DELETE", "/api/v1/conversations/{conversation_id}"): None,
    ("GET", "/api/v1/conversations/{conversation_id}/messages"): None,
    ("POST", "/api/v1/conversations/{conversation_id}/messages"): {"text": "Taken"},
    ("GET", "/api/v1/courses/{course_id}/assessments"): None,
    ("POST", "/api/v1/courses/{course_id}/assessments"): {"mode": "quiz"},
    ("GET", "/api/v1/assessments/{assessment_id}"): None,
    ("DELETE", "/api/v1/assessments/{assessment_id}"): None,
    ("POST", "/api/v1/assessments/{assessment_id}/start"): None,
    ("GET", "/api/v1/assessments/{assessment_id}/next"): None,
    ("PUT", "/api/v1/assessments/{assessment_id}/answers/{item_id}"): {
        "text": "Taken",
        "response_ms": 0,
    },
    ("POST", "/api/v1/assessments/{assessment_id}/submit"): None,
    ("GET", "/api/v1/assessments/{assessment_id}/result"): None,
    ("POST", "/api/v1/answers/{answer_id}/review"): {"reason": "Taken"},
    ("GET", "/api/v1/courses/{course_id}/mastery"): None,
    ("GET", "/api/v1/courses/{course_id}/readiness"): None,
    ("GET", "/api/v1/courses/{course_id}/marks"): None,
    ("GET", "/api/v1/courses/{course_id}/exam-prediction"): None,
    ("PUT", "/api/v1/courses/{course_id}/marks"): {
        "theory_credits": 3,
        "lab_credits": 0,
        "lab_share": 0,
        "parts": [{"kind": "final", "name": "F", "weight": 100, "marks": [{"out_of": 50}]}],
    },
    ("GET", "/api/v1/courses/{course_id}/papers"): None,
    ("GET", "/api/v1/courses/{course_id}/cards"): None,
    ("POST", "/api/v1/courses/{course_id}/cards"): {
        "question_id": str(uuid.uuid4()),
        "right": True,
    },
    ("GET", "/api/v1/courses/{course_id}/mistakes"): None,
    ("PATCH", "/api/v1/notifications/{notice_id}"): None,
    ("GET", "/api/v1/courses/{course_id}/plan"): None,
    ("POST", "/api/v1/courses/{course_id}/plan/undo"): None,
    ("GET", "/api/v1/study-tasks/{task_id}"): None,
    ("PATCH", "/api/v1/study-tasks/{task_id}"): {"status": "skipped"},
    ("POST", "/api/v1/approvals/{approval_id}"): {"approve": True},
    ("POST", "/api/v1/courses/{course_id}/agent-runs"): {"goal": "Taken"},
    ("GET", "/api/v1/courses/{course_id}/agent-runs"): None,
    ("GET", "/api/v1/agent-runs/{run_id}"): None,
    ("POST", "/api/v1/agent-runs/{run_id}/reply"): {"text": "Taken"},
    ("POST", "/api/v1/agent-runs/{run_id}/cancel"): None,
    ("POST", "/api/v1/agent-runs/{run_id}/resume"): None,
    ("GET", "/api/v1/assignment-templates/{template_id}"): None,
    ("PATCH", "/api/v1/assignment-templates/{template_id}"): {"name": "Taken"},
    ("DELETE", "/api/v1/assignment-templates/{template_id}"): None,
    ("POST", "/api/v1/assignment-templates/{template_id}/sample"): None,
    ("GET", "/api/v1/courses/{course_id}/assignments"): None,
    ("GET", "/api/v1/courses/{course_id}/assignments/next"): None,
    ("POST", "/api/v1/courses/{course_id}/assignments"): {"brief": "Taken"},
    ("GET", "/api/v1/assignments/{assignment_id}"): None,
    ("PATCH", "/api/v1/assignments/{assignment_id}"): {"title": "Taken"},
    ("DELETE", "/api/v1/assignments/{assignment_id}"): None,
    ("POST", "/api/v1/assignments/{assignment_id}/retry"): None,
    ("POST", "/api/v1/assignments/{assignment_id}/file"): None,
    ("PATCH", "/api/v1/assignment-parts/{part_id}"): {"text": "Taken"},
    ("POST", "/api/v1/assignment-parts/{part_id}/again"): {"wish": "Taken"},
    ("POST", "/api/v1/assignment-parts/{part_id}/undo"): None,
    ("PATCH", "/api/v1/admin/accounts/{account_id}"): {"closed": True},
    # Opens invented students only. More in test_samples.py.
    ("POST", "/api/v1/samples/{student_id}/open"): None,
}


def test_all_endpoints_with_ids_are_covered() -> None:
    assert {o for o in OPERATIONS if "{" in o[1] and o not in PUBLIC} == set(CHANGES)


@pytest.mark.parametrize("operation", CHANGES)
def test_a_stranger_gets_not_found(pair, operation) -> None:  # type: ignore[no-untyped-def]
    owner, stranger, semester, course = pair
    method, path = operation
    path = path.format(
        semester_id=semester["id"],
        course_id=course["id"],
        batch_id=owner.batch["id"],
        material_id=owner.batch["files"][0]["id"],
        number=1,
        account_id=owner.get("me").json()["id"],
        student_id=owner.get("me").json()["id"],
        **owner.map,
    )
    before = owner.get(f"courses/{course['id']}/materials").json()
    map_before = owner.get(f"courses/{course['id']}/map").json()
    assert len(map_before["topics"]) == 2 and map_before["links"]
    test, chat = (
        f"assessments/{owner.map['assessment_id']}/result",
        f"conversations/{owner.map['conversation_id']}/messages",
    )
    private = (
        "me/history",
        "me/readiness",
        "me/notifications",
        "approvals",
        f"agent-runs/{owner.map['run_id']}",
        "me/marks",
    )
    private = (*private, f"courses/{course['id']}/plan", "assignment-templates", "me/assignments")
    private = (*private, f"assignments/{owner.map['assignment_id']}")
    others_before = [owner.get(path).json() for path in private]
    assert all(others_before) and others_before[6]["proposal"]["tasks"]
    result_before, chat_before = owner.get(test).json(), owner.get(chat).json()
    assert result_before["questions"][0]["marks"] == 1 and chat_before[0]["paragraphs"]
    assert before["items"][0]["status"] == "ready"
    body = CHANGES[operation]
    field = "file" if method == "PUT" else "files"
    sent = {"files": {field: ("a.txt", b"Taken")}} if body is FILE else {"json": body}
    r = stranger.request(method, f"https://testserver{path}", params={"q": "testing"}, **sent)
    assert r.status_code == 404
    assert owner.get(f"courses/{course['id']}/materials").json() == before
    assert owner.get(f"courses/{course['id']}/map").json() == map_before
    assert owner.get(test).json() == result_before and owner.get(chat).json() == chat_before
    assert [owner.get(path).json() for path in private] == others_before
    assert len(owner.get(f"courses/{course['id']}/conversations").json()) == 1
    assert owner.get("semesters").json()["items"] == [semester]
    assert owner.get(f"courses/{course['id']}").json() == course


def test_lists_hold_only_own_records(pair) -> None:  # type: ignore[no-untyped-def]
    _, stranger, semester, _ = pair
    assert stranger.get("semesters").json()["total"] == 0
    assert stranger.get("courses").json()["total"] == 0
    r = stranger.get("courses", params={"semester_id": semester["id"]})
    assert r.json()["total"] == 0


def test_a_course_cannot_enter_a_strangers_semester(pair) -> None:  # type: ignore[no-untyped-def]
    _, stranger, semester, _ = pair
    r = stranger.post("courses", json={"semester_id": semester["id"], "title": "X"})
    assert r.status_code == 404
    mine = stranger.course(stranger.semester()["id"])
    r = stranger.patch(f"courses/{mine['id']}", json={"semester_id": semester["id"]})
    assert r.status_code == 404


def test_the_database_hides_rows_even_without_a_filter(pair) -> None:  # type: ignore[no-untyped-def]
    owner, stranger, _, _ = pair
    with Session(get_engine()) as db:
        assert db.scalars(select(Course)).all() == []  # nobody is logged in
    for who, expected in ((owner, 1), (stranger, 0)):
        with Session(get_engine()) as db:
            act_as(db, uuid.UUID(who.get("me").json()["id"]))
            assert len(db.scalars(select(Course)).all()) == expected
            for table in (
                Semester,
                UploadBatch,
                Material,
                Page,
                Chunk,
                *MAP_TABLES,
                *TEST_TABLES,
                *CHAT_TABLES,
                *PLAN_TABLES,
                *ASSIGNMENT_TABLES,
                *MARK_TABLES,
            ):
                assert len(db.scalars(select(table)).all()) == expected


def test_every_table_with_an_owner_has_row_level_security() -> None:
    with get_engine().connect() as conn:
        rows = conn.execute(
            text(
                "SELECT c.relname, c.relrowsecurity AND c.relforcerowsecurity FROM pg_class c "
                "JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'user_id' "
                "WHERE c.relkind = 'r' AND c.relnamespace = 'public'::regnamespace"
            )
        ).all()
    # These are looked up before anyone is known to be logged in, or by a message from Safepay.
    open_tables = {"refresh_tokens", "email_links", "payments"}
    assert {name for name, protected in rows if not protected} == open_tables


def test_the_database_refuses_writes_for_someone_else(pair) -> None:  # type: ignore[no-untyped-def]
    owner, stranger, semester, _ = pair
    owner_id = uuid.UUID(owner.get("me").json()["id"])
    stranger_id = uuid.UUID(stranger.get("me").json()["id"])
    sem_id = uuid.UUID(semester["id"])
    with Session(get_engine()) as db:
        act_as(db, stranger_id)
        db.add(Course(user_id=owner_id, semester_id=sem_id, title="X"))
        with pytest.raises(ProgrammingError, match="row-level security"):
            db.flush()
    with Session(get_engine()) as db:
        act_as(db, stranger_id)
        db.add(Course(user_id=stranger_id, semester_id=sem_id, title="X"))
        with pytest.raises(IntegrityError):
            db.flush()


def test_identity_does_not_leak_to_the_next_transaction(pair) -> None:  # type: ignore[no-untyped-def]
    owner = pair[0]
    with Session(get_engine()) as db:
        act_as(db, uuid.UUID(owner.get("me").json()["id"]))
        assert len(db.scalars(select(Course)).all()) == 1
        db.commit()
        assert db.scalars(select(Course)).all() == []
