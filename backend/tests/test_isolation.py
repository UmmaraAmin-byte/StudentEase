"""No student can reach another student's records, through the API or in the database."""

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

from app.db.models import Course, Semester
from app.db.session import act_as, get_engine
from app.main import app
from tests.conftest import Student

PUBLIC = {
    ("POST", "/api/v1/auth/register"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/refresh"),
    ("POST", "/api/v1/auth/logout"),
    ("GET", "/api/v1/health"),
}
OPERATIONS = [
    (method.upper(), path) for path, methods in app.openapi()["paths"].items() for method in methods
]


@pytest.mark.parametrize("method,path", [o for o in OPERATIONS if o not in PUBLIC])
def test_every_private_endpoint_needs_a_login(visitor: Student, method: str, path: str) -> None:
    for name in ("semester_id", "course_id"):
        path = path.replace("{" + name + "}", str(uuid.uuid4()))
    assert visitor.request(method, f"https://testserver{path}", json={}).status_code == 401


@pytest.fixture
def pair(new_student):  # type: ignore[no-untyped-def]
    owner, stranger = new_student(), new_student()
    semester = owner.semester()
    return owner, stranger, semester, owner.course(semester["id"])


# Every endpoint with an ID in its path must be listed here, or the test below fails.
CHANGES = {
    ("PATCH", "/api/v1/semesters/{semester_id}"): {"name": "Taken"},
    ("DELETE", "/api/v1/semesters/{semester_id}"): None,
    ("GET", "/api/v1/courses/{course_id}"): None,
    ("PATCH", "/api/v1/courses/{course_id}"): {"title": "Taken"},
    ("DELETE", "/api/v1/courses/{course_id}"): None,
}


def test_all_endpoints_with_ids_are_covered() -> None:
    assert {o for o in OPERATIONS if "{" in o[1]} == set(CHANGES)


@pytest.mark.parametrize("operation", CHANGES)
def test_a_stranger_gets_not_found(pair, operation) -> None:  # type: ignore[no-untyped-def]
    owner, stranger, semester, course = pair
    method, path = operation
    path = path.format(semester_id=semester["id"], course_id=course["id"])
    r = stranger.request(method, f"https://testserver{path}", json=CHANGES[operation])
    assert r.status_code == 404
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
            assert len(db.scalars(select(Semester)).all()) == expected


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
