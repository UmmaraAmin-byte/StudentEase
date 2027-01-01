"""History, the readiness report, export and deletion of the account."""

import io
import json
import uuid
import zipfile

import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from app import files_backup
from app.db.models import Base, TrainingInteraction, User
from app.db.session import act_as, get_engine
from app.platform import storage
from tests.conftest import PASSWORD, Student
from tests.test_agents import (  # noqa: F401 - fixtures
    course,
    examiner,
    leader,
    ready,
    with_plan,
)
from tests.test_agents import run as start_run
from tests.test_assessments import begin, database, play


@pytest.fixture
def busy(student: Student, ready: str, leader) -> str:  # type: ignore[no-untyped-def]  # noqa: F811
    """A course with a finished test, a plan, a finished task and shared answers."""
    student.put(
        "me/consents",
        json={"handwriting_llm": False, "model_training": True, "course_llm": True},
    )
    play(
        student, begin(student, ready, mode="quiz", level="medium", question_count=12), [True] * 12
    )
    active = with_plan(student, ready)
    student.patch(f"study-tasks/{active['tasks'][0]['id']}", json={"status": "done"})
    return ready


def test_history_lists_the_work_newest_first(student, busy) -> None:  # type: ignore[no-untyped-def]
    events = student.get("me/history").json()
    assert [e["at"] for e in events] == sorted((e["at"] for e in events), reverse=True)
    kinds = [e["kind"] for e in events]
    assert kinds[:3] == ["task", "plan", "test"] and set(kinds) <= {
        "task",
        "plan",
        "test",
        "document",
    }
    assert events[1]["text"] == "Started plan 1" and events[1]["path"] == f"/courses/{busy}/plan"
    assert events[2]["text"] == "Finished a quiz: 100%"


def test_the_parts_of_the_score_add_up(student, busy) -> None:  # type: ignore[no-untyped-def]
    report = student.get(f"courses/{busy}/readiness").json()
    parts = report["parts"]
    assert sum(p["points"] or 0 for p in parts) == pytest.approx(report["score"])
    assert sum(p["share"] for p in parts) == pytest.approx(1)
    assert [p["name"] for p in parts if p["points"] is None] == report["missing"]
    assert report["low"] <= report["score"] <= report["high"]
    assert len(report["history"]) == 1  # one for each finished test
    [row] = student.get("me/readiness").json()
    assert row["score"] == report["score"] and row["weakest"] and row["strongest"]


def test_export_holds_every_kind_of_record_and_no_secret(student, busy) -> None:  # type: ignore[no-untyped-def]
    me = student.get("me").json()
    storage.put(f"{me['id']}/{busy}/notes/original", b"my own notes")
    r = student.post("me/export")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(r.content)) as target:
        assert target.testzip() is None
        data = json.loads(target.read("data.json"))
        assert target.read(f"files/{busy}/notes/original") == b"my own notes"
    assert data["profile"]["email"] == student.email
    owned = {m.class_.__tablename__ for m in Base.registry.mappers if "user_id" in m.columns} - {
        "refresh_tokens",
        "email_links",
        "document_chunks",
    }
    assert owned <= set(data)
    assert (
        len(data["student_answers"]) == 12 and data["study_plans"] and data["training_interactions"]
    )
    with database(student) as db:
        user = db.get(User, uuid.UUID(me["id"]))
        assert user.password_hash not in r.text and "password_hash" not in json.dumps(data)
    storage.delete_student(uuid.UUID(me["id"]))


def test_an_export_does_not_give_away_coming_questions(student, ready, leader) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    begin(student, ready, mode="quiz", level="medium", question_count=3)
    r = student.post("me/export")
    with zipfile.ZipFile(io.BytesIO(r.content)) as target:
        assert json.loads(target.read("data.json"))["questions"] == []


def test_deleting_needs_the_password(student, busy) -> None:  # type: ignore[no-untyped-def]
    r = student.request("DELETE", "me", json={"password": "wrong password"})
    assert r.status_code == 422 and "password" in r.json()["error"]["fields"]
    assert student.get("me").status_code == 200


def test_deleting_leaves_nothing_of_the_student(student, new_student, busy) -> None:  # type: ignore[no-untyped-def]
    other = new_student()
    other_id, me = other.get("me").json()["id"], student.get("me").json()["id"]
    storage.put(f"{me}/{busy}/notes/original", b"x")
    storage.put(f"{other_id}/{busy}/notes/original", b"y")
    question = {"reason": "r", "next": "ask_student", "task": "", "question": "Which?"}
    run = start_run(student, busy, question)
    waiting = text("SELECT count(*) FROM checkpoints WHERE thread_id = :id")
    with Session(get_engine()) as db:
        assert db.scalars(select(TrainingInteraction)).all()
        assert db.scalar(waiting, {"id": run["id"]})
    r = student.request("DELETE", "me", json={"password": PASSWORD})
    assert r.status_code == 204

    assert student.get("me").status_code == 401
    assert student.post("auth/refresh").status_code == 401
    login = student.post("auth/login", json={"email": student.email, "password": PASSWORD})
    assert login.status_code == 401
    with Session(get_engine()) as db:
        act_as(db, uuid.UUID(me))
        for mapper in Base.registry.mappers:
            if "user_id" in inspect(mapper.class_).columns:
                rows = select(mapper.class_).where(mapper.class_.user_id == uuid.UUID(me))
                assert db.scalars(rows).all() == [], mapper.class_.__tablename__
        assert db.scalars(select(TrainingInteraction)).all() == []
        assert db.scalar(waiting, {"id": run["id"]}) == 0
    assert storage.list_keys(f"{me}/") == []
    assert len(storage.list_keys(f"{other_id}/")) == 1
    assert other.get("me").status_code == 200
    storage.delete_student(uuid.UUID(other_id))


def test_files_survive_a_backup() -> None:
    """Saves the whole test storage as a stream, loses one student's files and puts them back."""
    owner = uuid.uuid4()
    names = {
        f"{owner}/{owner}/a/original": b"one",
        f"{owner}/{owner}/b/pages/1.png": b"2" * 300_000,
    }
    for name, body in names.items():
        storage.put(name, body)
    saved = io.BytesIO()
    files_backup.save(saved)
    storage.delete_student(owner)
    assert storage.list_keys(f"{owner}/") == []
    saved.seek(0)
    files_backup.load(saved)
    assert {k: storage.open_stream(k).read() for k in storage.list_keys(f"{owner}/")} == names
    storage.delete_student(owner)
