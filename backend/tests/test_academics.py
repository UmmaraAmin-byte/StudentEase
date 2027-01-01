import pytest

from tests.conftest import Student

EXAM = "2099-01-20T09:00:00+05:00"


def test_semester_can_be_created_edited_and_deleted(student: Student) -> None:
    semester = student.semester()
    r = student.patch(f"semesters/{semester['id']}", json={"name": "Autumn 2026"})
    assert r.json()["name"] == "Autumn 2026"
    assert student.get("semesters").json()["total"] == 1
    assert student.delete(f"semesters/{semester['id']}").status_code == 204
    assert student.get("semesters").json() == {"items": [], "total": 0}


def test_semester_dates_must_be_in_order(student: Student) -> None:
    body = {"name": "X", "starts_on": "2026-09-01", "ends_on": "2026-09-01"}
    r = student.post("semesters", json=body)
    assert r.status_code == 422
    assert "ends_on" in r.json()["error"]["fields"]
    semester = student.semester()
    r = student.patch(f"semesters/{semester['id']}", json={"starts_on": "2028-01-01"})
    assert r.status_code == 422


def test_semester_name_is_unique_per_student(student: Student, new_student) -> None:
    student.semester()
    second = student.semester(name="Spring 2027")
    body = {"name": "Fall 2026", "starts_on": "2026-09-01", "ends_on": "2027-01-31"}
    assert student.post("semesters", json=body).status_code == 409
    r = student.patch(f"semesters/{second['id']}", json={"name": "Fall 2026"})
    assert r.status_code == 409
    new_student().semester()


def test_course_keeps_its_exam_settings(student: Student) -> None:
    semester = student.semester()
    course = student.course(
        semester["id"], code="CSC-440", exam_at=EXAM, exam_format="mixed", target_grade=85
    )
    saved = student.get(f"courses/{course['id']}").json()
    assert saved["exam_at"] == "2099-01-20T04:00:00Z"
    assert (saved["exam_format"], saved["target_grade"]) == ("mixed", 85)
    r = student.patch(f"courses/{course['id']}", json={"exam_at": None, "title": "SQE"})
    assert (r.json()["exam_at"], r.json()["title"]) == (None, "SQE")


@pytest.mark.parametrize(
    "field,value",
    [
        ("exam_at", "2020-01-01T09:00:00Z"),
        ("exam_at", "2099-01-20T09:00:00"),  # no time zone
        ("target_grade", 101),
        ("target_grade", 0),
        ("exam_format", "essay"),
        ("title", " "),
        ("title", None),
    ],
)
def test_bad_course_values_are_refused(student: Student, field: str, value: object) -> None:
    semester = student.semester()
    body = {"semester_id": semester["id"], "title": "T"} | {field: value}
    r = student.post("courses", json=body)
    assert r.status_code == 422
    assert field in r.json()["error"]["fields"]
    course = student.course(semester["id"])
    assert student.patch(f"courses/{course['id']}", json={field: value}).status_code == 422


def test_deleting_a_semester_deletes_its_courses(student: Student) -> None:
    keep, drop = student.semester(), student.semester(name="Spring 2027")
    kept = student.course(keep["id"])
    dropped = student.course(drop["id"])
    student.delete(f"semesters/{drop['id']}")
    assert student.get(f"courses/{dropped['id']}").status_code == 404
    assert student.get(f"courses/{kept['id']}").status_code == 200


def test_courses_are_ordered_by_exam_and_paged(student: Student) -> None:
    semester = student.semester()["id"]
    student.course(semester, title="No date")
    student.course(semester, title="Later", exam_at="2099-06-01T09:00:00Z")
    student.course(semester, title="Sooner", exam_at="2099-05-01T09:00:00Z")
    page = student.get("courses", params={"limit": 2}).json()
    assert [c["title"] for c in page["items"]] == ["Sooner", "Later"]
    assert page["total"] == 3
    rest = student.get("courses", params={"limit": 2, "offset": 2}).json()
    assert [c["title"] for c in rest["items"]] == ["No date"]


def test_health(visitor: Student) -> None:
    assert visitor.get("health").json() == {
        "status": "ok",
        "worker": "down",
    }  # none runs in the tests
