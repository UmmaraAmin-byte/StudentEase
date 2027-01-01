"""Security: attacks from the OWASP Top 10 that the other files do not cover.

Access to other accounts is in test_isolation.py, logins in test_auth.py, harmful files in
test_file_checks.py, and orders hidden in documents in test_attacks.py.
"""

import re
import uuid

import pytest
from sqlalchemy import text

from app.db.session import get_engine
from app.main import app
from tests.conftest import AGREED, PASSWORD, Student

INJECTIONS = [
    "' OR '1'='1",
    "'; DROP TABLE users; --",
    "1' UNION SELECT password_hash FROM users --",
    "' AND pg_sleep(5) --",
    "\\'; SELECT 1; --",
]
SCRIPT = "<script>alert(1)</script><img src=x onerror=alert(1)>"


@pytest.mark.parametrize("attack", INJECTIONS)
def test_sql_in_the_login_is_only_text(student: Student, visitor: Student, attack: str) -> None:
    for body in (
        {"email": student.email, "password": attack},
        {"email": f"{attack}@example.com", "password": PASSWORD},
    ):
        response = visitor.post("auth/login", json=body)
        assert response.status_code in (401, 422)
        assert "access_token" not in response.text


@pytest.mark.parametrize("attack", INJECTIONS)
def test_sql_in_a_search_is_only_text(student: Student, attack: str) -> None:
    course = student.new_course()
    student.upload_one(course, "notes.txt", b"Testing finds defects.")
    response = student.get(f"courses/{course}/search", params={"q": attack})
    assert response.status_code == 200 and response.elapsed.total_seconds() < 4
    assert "$argon2" not in response.text
    with get_engine().connect() as db:
        assert db.scalar(text("SELECT count(*) FROM users")) == 1


def test_sql_in_a_title_is_stored_as_it_is(student: Student) -> None:
    course = student.course(student.semester()["id"], title=INJECTIONS[1])
    assert student.get(f"courses/{course['id']}").json()["title"] == INJECTIONS[1]


def test_a_script_is_sent_as_data_and_never_as_a_page(student: Student) -> None:
    course = student.course(student.semester()["id"], title=SCRIPT)
    response = student.get(f"courses/{course['id']}")
    assert response.headers["content-type"] == "application/json"
    assert response.json()["title"] == SCRIPT  # the browser test checks that it does not run


def test_an_uploaded_web_page_is_not_shown_as_one(student: Student) -> None:
    file = student.upload_one(student.new_course(), "page.html", SCRIPT.encode())
    assert file["status"] == "rejected"


@pytest.mark.parametrize(
    "extra", [{"role": "admin"}, {"paid_until": "2099-01-01"}, {"email_confirmed_at": "2026-01-01"}]
)
def test_a_student_cannot_give_themselves_rights(
    student: Student, visitor: Student, extra: dict[str, str]
) -> None:
    assert student.patch("me", json={"full_name": "X"} | extra).status_code == 422
    body = {"email": "new@example.com", "password": PASSWORD, "full_name": "X", **AGREED}
    assert visitor.post("auth/register", json=body | extra).status_code == 422
    assert student.get("me").json()["role"] == "student"


ADMIN = [
    (method.upper(), path)
    for path, methods in app.openapi()["paths"].items()
    for method in methods
    if "/admin" in path
]


@pytest.mark.parametrize("method,path", ADMIN)
def test_a_student_finds_no_admin_endpoint(student: Student, method: str, path: str) -> None:
    path = re.sub(r"{\w+}", str(uuid.uuid4()), path)
    body = {"closed": True, "days": 30}
    response = student.request(method, f"https://testserver{path}", json=body)
    assert response.status_code in (404, 422)


def test_there_are_admin_endpoints_to_check() -> None:
    assert ADMIN


def test_another_website_cannot_read_the_api(student: Student) -> None:
    evil = {"Origin": "https://evil.example"}
    response = student.get("me", headers=evil)
    assert "access-control-allow-origin" not in response.headers
    ask = evil | {"Access-Control-Request-Method": "DELETE"}
    assert "access-control-allow-origin" not in student.options("me", headers=ask).headers


def test_the_cookie_alone_opens_nothing(student: Student) -> None:
    """So another website cannot act with the cookie of a student who is logged in."""
    del student.headers["Authorization"]
    assert student.cookies
    assert student.get("me").status_code == 401
    assert student.delete("me").status_code == 401


def test_no_answer_holds_a_password_or_its_hash(student: Student) -> None:
    for path in ("me", "courses", "semesters", "notifications"):
        response = student.get(path)
        assert "$argon2" not in response.text and "password" not in response.text


def test_errors_do_not_repeat_secrets(visitor: Student) -> None:
    response = visitor.post("auth/login", json={"email": "no-email", "password": "hunter2-secret"})
    assert response.status_code == 422 and "hunter2" not in response.text
