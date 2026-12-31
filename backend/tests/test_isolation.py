"""No student can reach another student's records, through the API or in the database."""

import re
import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

from app.db.models import (
    Chunk,
    Course,
    CourseMap,
    Material,
    Page,
    Semester,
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
    owner.map = add_map(uuid.UUID(owner.get("me").json()["id"]), uuid.UUID(course["id"]))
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
        db.add_all([link, conflict, source])
        db.flush()
        ids = {"topic_id": a, "link_id": link.id, "conflict_id": conflict.id}
        db.commit()
        return ids


MAP_TABLES = (CourseMap, TopicSource, TopicRelationship, TopicConflict)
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
        **owner.map,
    )
    before = owner.get(f"courses/{course['id']}/materials").json()
    map_before = owner.get(f"courses/{course['id']}/map").json()
    assert len(map_before["topics"]) == 2 and map_before["links"]
    assert before["items"][0]["status"] == "ready"
    body = CHANGES[operation]
    field = "file" if method == "PUT" else "files"
    sent = {"files": {field: ("a.txt", b"Taken")}} if body is FILE else {"json": body}
    r = stranger.request(method, f"https://testserver{path}", params={"q": "testing"}, **sent)
    assert r.status_code == 404
    assert owner.get(f"courses/{course['id']}/materials").json() == before
    assert owner.get(f"courses/{course['id']}/map").json() == map_before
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
            for table in (Semester, UploadBatch, Material, Page, Chunk, *MAP_TABLES):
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
    # Refresh tokens are looked up before anyone is known to be logged in.
    assert {name for name, protected in rows if not protected} == {"refresh_tokens"}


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
