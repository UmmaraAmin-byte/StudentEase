"""Hundreds of invented students: complete, marked as invented, and never mixed with real ones."""

import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import demo
from app.db.models import Consent, Purpose, Role, SampleStudent, User
from app.db.session import act_as, get_engine
from app.demo import course, curriculum, students
from app.platform import storage
from app.services import mastery, plans, training
from app.services.marks import COMSATS
from tests.conftest import Student
from tests.test_demo import _login

COUNT = 6


def test_the_courses_and_the_curriculum_fit() -> None:
    with_work = {c.code for c in course.class_courses()}
    used = set()
    for programme in curriculum.PROGRAMMES:
        for semester in range(1, 9):
            subjects = curriculum.subjects(programme, semester)
            used |= {s.code for s in subjects}
            assert 4 <= len(subjects) <= 5
            assert with_work & {s.code for s in subjects}  # nobody has an empty account
    assert with_work <= used
    for c in course.class_courses():
        assert sum(t.weight for t in c.topics) == 100
        bodies = [q.body for t in c.topics for q in t.questions]
        assert len(bodies) == len(set(bodies))
        for topic in c.topics:
            text = " ".join(s.text for s in topic.sections)
            assert all(q.quote in text and q.explanation for q in topic.questions)
    names = {curriculum.name(n) for n in range(1, 1001)}
    assert len(names) == 1000


def test_the_total_follows_the_rules_of_comsats() -> None:
    def part(kind: str, weight: float, got: float) -> dict:
        return {"kind": kind, "weight": weight, "marks": [{"got": got, "out_of": 10}]}

    assert students.total_of([part("quiz", 40, 5), part("final", 60, 10)], 0) == (80, [])
    total, halves = students.total_of([part("final", 100, 9), part("lab_final", 100, 4)], 25)
    assert total == 77.5 and halves == [90, 40]


@pytest.fixture(autouse=True)
def _no_files_left() -> Iterator[None]:
    """The ids are always the same, so files of a failed run would be found by the next."""

    def clean() -> None:
        for number in range(1, COUNT + 1):
            storage.delete_student(students.id_of(number))

    clean()
    yield
    clean()


def _as_demo() -> Student:
    with Session(get_engine()) as db:
        db.add(
            User(
                email=demo.EMAIL,
                password_hash=students.security.hash_password(demo.PASSWORD),
                full_name=demo.NAME,
                terms_version=students.access.TERMS_VERSION,
            )
        )
        db.commit()
    return _login()


def test_sample_students(student: Student, monkeypatch: pytest.MonkeyPatch, capsys) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(students, "_check_services", lambda: None)
    own = student.new_course()
    shown = _as_demo()
    assert not shown.get("me").json()["sees_samples"]
    assert shown.get("samples").status_code == 404

    students.main(["load", "--count", "2"])
    assert "Added 2" in capsys.readouterr().out
    students.main(["load", "--count", str(COUNT)])  # goes on where it stopped
    assert f"Added {COUNT - 2}" in capsys.readouterr().out
    students.main(["load", "--count", str(COUNT)])
    assert "Added 0" in capsys.readouterr().out

    found = shown.get("samples").json()
    assert found["total"] == found["summary"]["students"] == COUNT
    assert found["main"] is None and shown.get("me").json()["sees_samples"]
    one = found["items"][0]
    assert shown.get("samples", params={"q": one["registration"]}).json()["total"] == 1
    assert shown.get("samples", params={"semester": one["semester"]}).json()["total"] >= 1
    best = shown.get("samples", params={"sort": "best_cgpa"}).json()["items"]
    points = [s["cgpa"] for s in best if s["cgpa"] is not None]
    assert points == sorted(points, reverse=True)

    # Every student has a complete account, and each page of it opens.
    for row in found["items"]:
        r = shown.post(f"samples/{row['id']}/open")
        assert r.status_code == 200, r.text
        as_one = Student(row["email"])
        as_one.use(r.json()["access_token"])
        me = as_one.get("me").json()
        assert me["sample"] and me["sees_samples"] and me["full_name"] == row["full_name"]
        assert len(as_one.get("semesters").json()["items"]) == row["semester"]
        courses = as_one.get("courses", params={"limit": 100}).json()["items"]
        assert len(courses) == row["courses"] >= 4
        assert all(c["exam_at"] and c["target_grade"] for c in courses)
        marks = as_one.get("me/marks").json()
        assert len(marks) == len(courses) and all(x["saved"] for x in marks)
        assert sum(x["final_grade"] is not None for x in marks) == sum(
            c["semester_id"] != courses_now(as_one, row["semester"]) for c in courses
        )
        points = {b["letter"]: b["points"] for b in COMSATS["bands"]}
        done = [
            (x["theory_credits"] + x["lab_credits"], points[x["final_grade"]])
            for x in marks
            if x["final_grade"]
        ]
        if done:
            assert row["cgpa"] == pytest.approx(
                sum(c * p for c, p in done) / sum(c for c, _ in done)
            )
        files = 0
        for c in courses:
            materials = as_one.get(f"courses/{c['id']}/materials").json()["items"]
            files += len(materials)
            for page in (
                "map",
                "mastery",
                "readiness",
                "plan",
                "cards",
                "mistakes",
                "exam-prediction",
            ):
                answer = as_one.get(f"courses/{c['id']}/{page}")
                assert answer.status_code == 200, (page, answer.text)
            if materials:
                assert {x["status"] for x in materials} == {"ready"}
                hits = as_one.get(f"courses/{c['id']}/search", params={"q": "data"}).json()
                assert hits["items"]
                tests = as_one.get(f"courses/{c['id']}/assessments").json()
                assert {"finished", "ready"} == {t["stage"] for t in tests}
                waiting = next(t for t in tests if t["stage"] == "ready")
                # It can be taken without any AI.
                assert as_one.post(f"assessments/{waiting['id']}/start").status_code == 200
        assert len(storage.list_keys(f"{row['id']}/")) == files
        assert as_one.get("me/today").status_code == 200

    # A real student sees nothing of it, and nobody can open a real one.
    assert student.get("samples").status_code == 404
    assert not student.get("me").json()["sees_samples"]
    assert student.post(f"samples/{one['id']}/open").status_code == 404
    real = student.get("me").json()["id"]
    assert shown.post(f"samples/{real}/open").status_code == 404
    assert as_one.post(f"samples/{real}/open").status_code == 404
    back = as_one.get("samples").json()["main"]
    assert as_one.post(f"samples/{back['id']}/open").status_code == 200

    with Session(get_engine()) as db:
        ids = list(db.scalars(select(SampleStudent.student_id)))
        assert not set(ids) & set(plans.everyone(db)) and uuid.UUID(real) in plans.everyone(db)
        # Ticking the box for one of them still teaches the model nothing.
        act_as(db, ids[0])
        db.add(Consent(user_id=ids[0], purpose=Purpose.model_training))
        db.flush()
        assert mastery.share_for_training(db, ids[0]) == 0
        assert training.shared(db).students == 0
        db.rollback()

    # The administrator counts real students only.
    with Session(get_engine()) as db:
        db.get_one(User, uuid.UUID(real)).role = Role.admin
        db.commit()
    overview = student.get("admin/overview").json()
    assert overview["samples"] == COUNT and overview["students"] == 2
    people = student.get("admin/accounts").json()["items"]
    assert sum(p["sample"] for p in people) == COUNT
    assert student.get("samples").json()["total"] == COUNT

    students.main(["remove"])
    with Session(get_engine()) as db:
        assert db.scalar(select(func.count()).select_from(SampleStudent)) == 0
        assert db.scalar(select(func.count()).select_from(User)) == 2
    assert all(storage.list_keys(f"{i}/") == [] for i in ids)
    assert student.get(f"courses/{own}").status_code == 200


def courses_now(student: Student, semester: int) -> str:
    rows = student.get("semesters").json()["items"]
    return next(s["id"] for s in rows if s["name"] == f"Semester {semester}")


def test_a_cut_off_load_leaves_no_half_student(monkeypatch: pytest.MonkeyPatch) -> None:
    def stop(*_: object) -> None:
        raise RuntimeError("stop")

    first = course.class_courses()[:1]
    monkeypatch.setattr(course, "class_courses", lambda: first)
    monkeypatch.setattr(students, "_check_services", lambda: None)
    monkeypatch.setattr(students.SampleStudent, "_plan", stop)
    with pytest.raises(RuntimeError):
        students.main(["load", "--count", "1"])
    with Session(get_engine()) as db:
        assert db.scalar(select(func.count()).select_from(User)) == 0
    assert storage.list_keys(f"{students.id_of(1)}/") == []


def test_only_one_load_at_a_time() -> None:
    lock = students._alone(get_engine())
    try:
        with pytest.raises(SystemExit, match="being changed"):
            students.main(["load", "--count", "1"])
    finally:
        lock.close()
