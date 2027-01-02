"""The sample data: complete, repeatable, and no danger for anybody else's account."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app import demo
from app.config import get_settings
from app.db.models import Course, CourseMarks, GradingRules, Notification, Question, User
from app.db.session import act_as, get_engine
from app.demo import course, load
from app.platform import storage
from tests.conftest import Student


def test_every_prepared_question_is_complete() -> None:
    for c in course.courses():
        assert sum(t.weight for t in c.topics) == 100
        bodies = [q.body for t in c.topics for q in t.questions]
        assert len(bodies) == len(set(bodies))
        for topic in c.topics:
            text = " ".join(s.text for s in topic.sections)
            for q in topic.questions:
                assert q.quote in text and q.explanation
                assert len(q.options) == (4 if q.type == "mcq" else 0)
                assert all(why for _, why in q.options[1:])
                assert len(q.points) == len(q.marks)


def _login(password: str = demo.PASSWORD) -> Student:
    student = Student(demo.EMAIL)
    answer = student.post("auth/login", json={"email": demo.EMAIL, "password": password})
    assert answer.status_code == 200, answer.text
    student.use(answer.json()["access_token"])
    return student


def test_the_sample_data(student: Student, monkeypatch: pytest.MonkeyPatch, capsys) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(load, "_check_services", lambda: None)
    own = student.new_course()
    load.main(["load"])
    assert demo.PASSWORD in capsys.readouterr().out

    shown = _login()
    courses = {c["code"]: c["id"] for c in shown.get("courses").json()["items"]}
    assert set(courses) == {"SE-412", "CS-314", "CS-322"}
    main = courses["SE-412"]
    tests = shown.get(f"courses/{main}/assessments").json()
    tests = tests["items"] if isinstance(tests, dict) else tests
    assert {"finished", "ready"} == {t["stage"] for t in tests}
    assert {"quiz", "mock", "diagnostic"} == {t["mode"] for t in tests}
    assert shown.get("me/today").status_code == 200

    (sheet,) = shown.get(f"courses/{courses['CS-314']}/assignments").json()
    sheet = shown.get(f"assignments/{sheet['id']}").json()
    assert sheet["stage"] == "ready" and all(p["text"] for p in sheet["parts"])
    assert len(sheet["sources"]) == 7  # every prepared quote was found in the lectures
    assert "source_gone" not in {c["kind"] for c in sheet["checks"]}

    # Nothing lies in the future, and the history covers a month.
    with Session(get_engine()) as db:
        user = db.scalars(select(User).where(User.email == demo.EMAIL)).one()
        act_as(db, user.id)
        now = datetime.now(UTC)
        assert (now - user.created_at).days >= 30
        assert db.scalar(select(func.max(Notification.created_at))) <= now
        assert db.scalar(select(func.max(Question.created_at))) <= now
        named = db.scalars(select(Question.llm_model).distinct()).all()
        assert named == ["sample data"]  # it never claims that an AI wrote them

    # Every course has marks, and a practice lab exam waits in the course with a lab.
    assert all(m["saved"] and m["target"] for m in shown.get("me/marks").json())
    lab = courses["CS-314"]

    def exams() -> list[dict]:
        rows = shown.get(f"courses/{lab}/assessments").json()
        return [t for t in rows if t["paper"] == "lab_final" and t["stage"] == "ready"]

    assert len(exams()) == 1 and "project" in exams()[0]["types"]

    with pytest.raises(SystemExit, match="exists already"):
        load.main(["load"])

    # A sample student of an earlier version gets what is new, once.
    shown.delete(f"assessments/{exams()[0]['id']}")
    with Session(get_engine()) as db:
        act_as(db, user.id)
        for table in (CourseMarks, GradingRules):
            db.execute(delete(table))
        db.commit()
    with pytest.raises(SystemExit, match="Added marks and a lab exam.$"):
        load.main(["load"])
    assert len(exams()) == 1 and all(m["saved"] for m in shown.get("me/marks").json())
    with pytest.raises(SystemExit, match="exists already"):
        load.main(["load"])
    assert shown.delete(f"assignments/{sheet['id']}").status_code == 204
    with pytest.raises(SystemExit, match="Added an assignment.$"):
        load.main(["load"])
    (again,) = shown.get(f"courses/{lab}/assignments").json()
    assert again["stage"] == "ready" and again["title"] == sheet["title"]
    with pytest.raises(SystemExit, match="exists already"):
        load.main(["load"])
    load.main(["remove"])
    with Session(get_engine()) as db:
        assert db.scalar(select(User.id).where(User.email == demo.EMAIL)) is None
        act_as(db, user.id)
        assert not db.scalar(select(func.count()).select_from(Course))
    assert list(storage.list_keys(f"{user.id}/")) == []
    assert student.get(f"courses/{own}").status_code == 200


def test_a_public_server_needs_its_own_password(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "public_url", "https://exam.example.com")
    with pytest.raises(SystemExit, match="--password"):
        load.main(["load"])


def test_a_part_that_does_not_answer_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "ml_url", "http://127.0.0.1:1")
    with pytest.raises(SystemExit, match="does not answer"):
        load.main(["load"])


def test_a_failed_load_leaves_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    def stop(*_: object) -> None:
        raise RuntimeError("stop")

    monkeypatch.setattr(load, "_check_services", lambda: None)
    monkeypatch.setattr(load.Student, "build_map", stop)
    with pytest.raises(RuntimeError):
        load.main(["load"])
    assert load.find() is None
