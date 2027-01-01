from datetime import UTC, datetime, timedelta

import jwt
import pytest
from sqlalchemy import text

from app.config import get_settings
from app.db.session import get_engine
from tests.conftest import AGREED, PASSWORD, Student

COOKIE = "examready_refresh"


def test_register_then_log_in(visitor: Student) -> None:
    visitor.sign_up()
    assert visitor.get("me").json()["email"] == visitor.email
    again = Student(visitor.email.upper())
    r = again.post("auth/login", json={"email": again.email, "password": PASSWORD})
    assert r.status_code == 200


def test_password_is_hashed_with_argon2id(student: Student) -> None:
    with get_engine().connect() as conn:
        stored = conn.scalar(text("SELECT password_hash FROM users"))
    assert stored.startswith("$argon2id$")


def test_wrong_password_and_unknown_email_look_the_same(student: Student) -> None:
    bodies = []
    for email in (student.email, "nobody@example.com"):
        r = Student().post("auth/login", json={"email": email, "password": "wrong password"})
        assert r.status_code == 401
        bodies.append((r.json()["error"]["code"], r.json()["error"]["message"]))
    assert bodies[0] == bodies[1]


def test_email_can_be_used_once(student: Student) -> None:
    r = Student().post(
        "auth/register",
        json={"email": student.email.upper(), "password": PASSWORD, "full_name": "Copy", **AGREED},
    )
    assert r.status_code == 409
    assert "email" in r.json()["error"]["fields"]


def test_short_password_is_refused_without_echoing_it(visitor: Student) -> None:
    r = visitor.post(
        "auth/register",
        json={"email": "a@example.com", "password": "short", "full_name": "A", **AGREED},
    )
    assert r.status_code == 422
    assert "password" in r.json()["error"]["fields"]
    assert "short" not in r.text


def test_refresh_cookie_is_protected(visitor: Student) -> None:
    r = visitor.post(
        "auth/register",
        json={"email": "c@example.com", "password": PASSWORD, "full_name": "C", **AGREED},
    )
    cookie = r.headers["set-cookie"].lower()
    for flag in ("httponly", "secure", "samesite=strict", "path=/api/v1/auth"):
        assert flag in cookie


def test_refresh_changes_the_token(student: Student) -> None:
    before = student.cookies[COOKIE]
    r = student.post("auth/refresh")
    assert r.status_code == 200
    assert student.cookies[COOKIE] != before
    student.use(r.json()["access_token"])
    assert student.get("me").status_code == 200


def test_reusing_an_old_refresh_token_ends_the_session(student: Student) -> None:
    stolen = student.cookies[COOKIE]
    assert student.post("auth/refresh").status_code == 200
    thief = Student()
    thief.cookies.set(COOKIE, stolen)
    assert thief.post("auth/refresh").status_code == 401
    # The newest token stops working too, because we cannot tell who the thief is.
    assert student.post("auth/refresh").status_code == 401


def test_expired_refresh_token_is_refused(student: Student) -> None:
    with get_engine().begin() as conn:
        conn.execute(text("UPDATE refresh_tokens SET expires_at = now() - interval '1 second'"))
    assert student.post("auth/refresh").status_code == 401


def test_log_out_ends_this_session_only(student: Student) -> None:
    other = Student(student.email)
    other.post("auth/login", json={"email": other.email, "password": PASSWORD})
    token = student.cookies[COOKIE]
    assert student.post("auth/logout").status_code == 204
    assert COOKIE not in student.cookies
    replay = Student()
    replay.cookies.set(COOKIE, token)
    assert replay.post("auth/refresh").status_code == 401
    assert other.post("auth/refresh").status_code == 200


@pytest.mark.parametrize("key,alg", [("another-secret-that-is-long-enough", "HS256"), ("", "none")])
def test_forged_access_token_is_refused(student: Student, key: str, alg: str) -> None:
    user_id = student.get("me").json()["id"]
    exp = datetime.now(UTC) + timedelta(hours=1)
    student.use(jwt.encode({"sub": user_id, "exp": exp}, key or None, algorithm=alg))
    assert student.get("me").status_code == 401


def test_expired_access_token_is_refused(student: Student) -> None:
    from app.config import get_settings

    key = get_settings().jwt_secret.get_secret_value()
    user_id = student.get("me").json()["id"]
    exp = datetime.now(UTC) - timedelta(seconds=1)
    student.use(jwt.encode({"sub": user_id, "exp": exp}, key, algorithm="HS256"))
    assert student.get("me").status_code == 401


def test_login_attempts_are_limited(student: Student) -> None:
    attacker = Student()
    codes = [
        attacker.post(
            "auth/login", json={"email": student.email, "password": f"guess {i}"}
        ).status_code
        for i in range(11)
    ]
    assert codes == [401] * 10 + [429]


def test_profile_changes_survive_a_new_login(student: Student) -> None:
    r = student.patch("me", json={"institution": "Example University", "daily_minutes": 90})
    assert r.status_code == 200
    again = Student(student.email)
    login = again.post("auth/login", json={"email": again.email, "password": PASSWORD})
    again.use(login.json()["access_token"])
    me = again.get("me").json()
    assert (me["institution"], me["daily_minutes"]) == ("Example University", 90)


@pytest.mark.parametrize(
    "body",
    [
        {"role": "admin"},
        {"daily_minutes": 5},
        {"time_zone": "Mars/Base"},
        {"full_name": None},
        {"full_name": "   "},
    ],
)
def test_bad_profile_changes_are_refused(student: Student, body: dict) -> None:
    assert student.patch("me", json=body).status_code == 422
    assert student.get("me").json()["role"] == "student"


def test_cookie_follows_the_prefix_of_the_host(
    visitor: Student, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "path_prefix", "/~/+")
    r = visitor.post(
        "auth/register",
        json={"email": visitor.email, "password": PASSWORD, "full_name": "Ana", **AGREED},
    )
    assert "Path=/~/+/api/v1/auth;" in r.headers["set-cookie"]
