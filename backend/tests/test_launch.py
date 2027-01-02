"""What a public site needs: email links, terms, passes, fair limits and the admin page."""

import hashlib
import hmac
import json
import re
import smtplib
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app import admin
from app.config import get_settings
from app.db.models import Consent, EmailLink, Payment, User
from app.db.session import act_as, get_engine
from app.platform import llm, mail, safepay
from app.platform.store import get_redis
from app.services import consents, operations
from app.workers import tasks
from tests.conftest import AGREED, PASSWORD, Student

NEW = "another long password"


@pytest.fixture
def post(monkeypatch: pytest.MonkeyPatch) -> list:  # type: ignore[type-arg]
    """An SMTP account that keeps what it is given."""
    sent: list = []

    class Server:
        def __init__(self, host: str, port: int, timeout: int) -> None:
            self.encrypted = False

        def __enter__(self):  # type: ignore[no-untyped-def]
            return self

        def __exit__(self, *_: object) -> None: ...

        def starttls(self, context: object) -> None:
            self.encrypted = True

        def login(self, user: str, password: str) -> None:
            assert self.encrypted  # a password never travels in the open

        def send_message(self, message) -> None:  # type: ignore[no-untyped-def]
            sent.append(message)

    monkeypatch.setattr(smtplib, "SMTP", Server)
    for name, value in {"smtp_host": "mail", "smtp_user": "u", "mail_from": "a@b.example"}.items():
        monkeypatch.setattr(get_settings(), name, value)
    return sent


def token_in(message) -> str:  # type: ignore[no-untyped-def]
    found = re.search(r"#(\S+)", message.get_content())
    assert found
    return found[1]


def change(student: Student, **values: object) -> None:
    with get_engine().begin() as conn:
        conn.execute(update(User).where(User.email == student.email).values(**values))


def days_ago(days: int) -> datetime:
    return datetime.now(UTC) - timedelta(days=days)


# --- Email links ------------------------------------------------------------------------------


def test_an_address_must_be_confirmed_before_anything_costs_money(post, visitor: Student) -> None:  # type: ignore[no-untyped-def]
    student = visitor.sign_up()
    assert post[0]["To"] == student.email
    me = student.get("me").json()
    assert me["must_confirm_email"] and not me["email_confirmed"]
    course = student.new_course()
    files = [("files", ("a.txt", b"Text about testing."))]
    r = student.post(f"courses/{course}/uploads", files=files)
    assert (r.status_code, r.json()["error"]["code"]) == (409, "email_not_confirmed")

    token = token_in(post[0])
    assert Student().post("auth/confirm", json={"token": token}).status_code == 204
    assert not student.get("me").json()["must_confirm_email"]
    assert student.post(f"courses/{course}/uploads", files=files).status_code == 202
    assert Student().post("auth/confirm", json={"token": token}).status_code == 410
    student.post("auth/confirm/send")
    assert len(post) == 1  # nothing is left to confirm


def test_a_forgotten_password(post, student: Student) -> None:  # type: ignore[no-untyped-def]
    post.clear()
    known = Student().post("auth/forgot", json={"email": student.email.upper()})
    unknown = Student().post("auth/forgot", json={"email": "nobody@example.com"})
    assert (known.status_code, known.content) == (unknown.status_code, unknown.content)
    assert known.status_code == 204 and len(post) == 1
    token = token_in(post[0])
    with get_engine().connect() as conn:
        assert token not in str(conn.execute(text("SELECT * FROM email_links")).all())

    # A link for one purpose does not work for the other.
    assert Student().post("auth/confirm", json={"token": token}).status_code == 410
    r = Student().post("auth/reset", json={"token": token, "password": "short"})
    assert r.status_code == 422
    body = {"token": token, "password": NEW}
    assert Student().post("auth/reset", json=body).status_code == 204
    assert Student().post("auth/reset", json=body).status_code == 410
    assert student.post("auth/refresh").status_code == 401  # a thief is logged out too
    log_in = {"email": student.email}
    assert Student().post("auth/login", json=log_in | {"password": PASSWORD}).status_code == 401
    assert Student().post("auth/login", json=log_in | {"password": NEW}).status_code == 200


def test_old_links_stop_working(post, student: Student) -> None:  # type: ignore[no-untyped-def]
    post.clear()
    for _ in range(2):
        Student().post("auth/forgot", json={"email": student.email})
    first, second = (token_in(m) for m in post)
    r = Student().post("auth/reset", json={"token": first, "password": NEW})
    assert r.status_code == 410
    with get_engine().begin() as conn:
        conn.execute(update(EmailLink).values(expires_at=days_ago(1)))
    r = Student().post("auth/reset", json={"token": second, "password": NEW})
    assert r.status_code == 410


def test_without_email_the_operator_can_make_a_link(student: Student, capsys) -> None:  # type: ignore[no-untyped-def]
    r = Student().post("auth/forgot", json={"email": student.email})
    assert r.json()["error"]["code"] == "no_email"
    admin.main(["reset-link", student.email])
    token = capsys.readouterr().out.strip().split("#")[1]
    r = Student().post("auth/reset", json={"token": token, "password": NEW})
    assert r.status_code == 204


def test_changing_the_password_ends_other_sessions(student: Student) -> None:
    other = Student(student.email)
    other.post("auth/login", json={"email": student.email, "password": PASSWORD})
    r = student.post("auth/password", json={"current": "wrong", "new": NEW})
    assert r.json()["error"]["fields"] == {"current": "This password is not correct"}
    r = student.post("auth/password", json={"current": PASSWORD, "new": NEW})
    assert r.status_code == 200
    assert student.post("auth/refresh").status_code == 200
    assert other.post("auth/refresh").status_code == 401


# --- Terms ------------------------------------------------------------------------------------


@pytest.mark.parametrize("missing", ["is_adult", "accepts_terms"])
def test_nobody_registers_without_the_terms(visitor: Student, missing: str) -> None:
    body = {"email": visitor.email, "password": PASSWORD, "full_name": "A"} | AGREED
    for wrong in (body | {missing: False}, {k: v for k, v in body.items() if k != missing}):
        assert visitor.post("auth/register", json=wrong).status_code == 422


def test_new_terms_are_accepted_again(student: Student) -> None:
    change(student, terms_version="2020-01-01")
    assert not student.get("me").json()["terms_accepted"]
    course = student.new_course()
    r = student.post(f"courses/{course}/uploads", files=[("files", ("a.txt", b"Text."))])
    assert r.json()["error"]["code"] == "terms_needed"
    assert student.post("me/terms", json=AGREED).json()["terms_accepted"]


def test_closed_sign_ups(visitor: Student, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "signups_open", False)
    body = {"email": visitor.email, "password": PASSWORD, "full_name": "A"} | AGREED
    assert visitor.post("auth/register", json=body).json()["error"]["code"] == "signups_closed"


# --- Passes -----------------------------------------------------------------------------------


class FakeSafepay:
    """Answers like Safepay's documented API."""

    def __init__(self) -> None:
        self.state = "TRACKER_STARTED"
        self.orders: list[dict] = []
        self.down = False

    def __call__(self, method: str, url: str, **request) -> httpx.Response:  # type: ignore[no-untyped-def]
        assert request["headers"] == {"X-SFPY-MERCHANT-SECRET": "secret"}
        assert url.startswith("https://sandbox.api.getsafepay.com/")
        status, data = (500, {}) if self.down else (200, self.answer(url, request["json"]))
        return httpx.Response(status, json={"data": data}, request=httpx.Request(method, url))

    def answer(self, url: str, body: dict | None) -> object:
        if url.endswith("/order/payments/v3/"):
            self.orders.append(body or {})
            return {"tracker": {"token": f"track_{len(self.orders)}", "state": self.state}}
        if url.endswith("/client/passport/v1/token"):
            return "tbt"
        return {"tracker": {"state": self.state}}

    def tell(self, tracker: str = "track_1", key: str = "hook", **over: object) -> httpx.Response:
        data = {"tracker": tracker, "state": "TRACKER_ENDED", "amount": 50000, "currency": "PKR"}
        body = json.dumps({"type": "payment.succeeded", "data": data | over}).encode()
        signature = hmac.new(key.encode(), body, hashlib.sha512).hexdigest()
        headers = {"X-SFPY-SIGNATURE": signature}
        return Student().post("payments/safepay", content=body, headers=headers)


@pytest.fixture
def pay(monkeypatch: pytest.MonkeyPatch) -> FakeSafepay:
    fake = FakeSafepay()
    monkeypatch.setattr(safepay.httpx, "request", fake)
    settings = get_settings()
    monkeypatch.setattr(settings, "price_pkr", 500)
    monkeypatch.setattr(settings, "safepay_api_key", "sec_1")
    for name, value in (("safepay_secret_key", "secret"), ("safepay_webhook_secret", "hook")):
        monkeypatch.setattr(settings, name, type(settings.jwt_secret)(value))
    return fake


def access_days(student: Student) -> float:
    end = datetime.fromisoformat(student.get("me").json()["access_until"])
    return (end - datetime.now(UTC)).total_seconds() / 86400


def test_after_the_trial_a_pass_opens_uploads_and_ai(pay: FakeSafepay, student: Student) -> None:
    assert access_days(student) == pytest.approx(7, abs=0.01)
    course = student.new_course()
    change(student, created_at=days_ago(8))
    files = [("files", ("a.txt", b"Text about testing."))]
    r = student.post(f"courses/{course}/uploads", files=files)
    assert (r.status_code, r.json()["error"]["code"]) == (402, "pass_needed")
    assert student.get("courses").json()["total"] == 1  # what is there stays open
    assert student.post("me/export").status_code == 200

    begun = student.post("me/pass").json()
    url = begun["url"]
    assert begun["tracker"] == "track_1"
    assert url.startswith("https://sandbox.api.getsafepay.com/embedded/?")
    assert pay.orders[0]["amount"] == 50000 and pay.orders[0]["currency"] == "PKR"
    assert student.email not in json.dumps(pay.orders)
    # Coming back from the payment page proves nothing by itself.
    assert student.post("me/pass/check", json={"tracker": "track_1"}).json() == {"paid": False}
    assert access_days(student) < 0
    pay.state = "TRACKER_ENDED"
    assert student.post("me/pass/check", json={"tracker": "track_1"}).json() == {"paid": True}
    assert access_days(student) == pytest.approx(30, abs=0.01)
    assert student.post(f"courses/{course}/uploads", files=files).status_code == 202


def test_a_payment_counts_once_and_adds_to_the_time_left(
    pay: FakeSafepay, student: Student
) -> None:
    student.post("me/pass")
    for _ in range(3):
        assert pay.tell().status_code == 204
    pay.state = "TRACKER_ENDED"
    student.post("me/pass/check", json={"tracker": "track_1"})
    tasks.check_payments()
    assert access_days(student) == pytest.approx(37, abs=0.01)


def test_false_messages_open_nothing(pay: FakeSafepay, student: Student) -> None:
    student.post("me/pass")
    assert pay.tell(key="guess").status_code == 401
    assert Student().post("payments/safepay", content=b"{").status_code == 401
    for wrong in ({"amount": 100}, {"currency": "USD"}, {"state": "TRACKER_STARTED"}):
        assert pay.tell(**wrong).status_code == 204
    assert pay.tell(tracker="track_unknown").status_code == 204
    assert access_days(student) < 8


def test_a_payment_belongs_to_the_one_who_paid(pay: FakeSafepay, new_student) -> None:  # type: ignore[no-untyped-def]
    owner, other = new_student(), new_student()
    owner.post("me/pass")
    pay.state = "TRACKER_ENDED"
    assert other.post("me/pass/check", json={"tracker": "track_1"}).status_code == 404


def test_a_lost_message_is_found_later(pay: FakeSafepay, student: Student) -> None:
    student.post("me/pass")
    pay.state = "TRACKER_ENDED"
    tasks.check_payments()
    assert access_days(student) < 8  # too early: the student may still be on the page
    with get_engine().begin() as conn:
        conn.execute(update(Payment).values(created_at=datetime.now(UTC) - timedelta(minutes=11)))
    tasks.check_payments()
    assert access_days(student) == pytest.approx(37, abs=0.01)


def test_payment_problems_are_told(pay: FakeSafepay, student: Student, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    pay.down = True
    assert student.post("me/pass").status_code == 503
    monkeypatch.setattr(get_settings(), "safepay_api_key", "")
    assert student.post("me/pass").json()["error"]["code"] == "payment_not_set_up"


def test_the_sandbox_works_without_signed_messages(
    pay: FakeSafepay, student: Student, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "safepay_webhook_secret", type(settings.jwt_secret)(""))
    student.post("me/pass")
    assert pay.tell(key="").status_code == 401  # nobody can sign with the missing secret
    pay.state = "TRACKER_ENDED"
    assert student.post("me/pass/check", json={"tracker": "track_1"}).json() == {"paid": True}


def test_real_money_needs_every_key(monkeypatch: pytest.MonkeyPatch) -> None:
    def start(**over: str) -> None:
        for name, value in over.items():
            monkeypatch.setenv(name, value)
        get_settings.__wrapped__()

    with pytest.raises(RuntimeError, match="secret key"):
        start(SAFEPAY_API_KEY="sec_1", SAFEPAY_SECRET_KEY="", SAFEPAY_WEBHOOK_SECRET="")
    start(SAFEPAY_SECRET_KEY="secret")  # enough for the sandbox
    with pytest.raises(RuntimeError, match="webhook secret"):
        start(SAFEPAY_ENVIRONMENT="production")
    with pytest.raises(RuntimeError, match="only for tests"):
        start(SAFEPAY_WEBHOOK_SECRET="hook", SAFEPAY_URL="http://127.0.0.1:4181")


def test_a_sale_outlives_the_account_without_the_student(
    pay: FakeSafepay, student: Student
) -> None:
    student.post("me/pass")
    pay.tell()
    r = student.request("DELETE", "me", json={"password": PASSWORD})
    assert r.status_code == 204
    with Session(get_engine()) as db:
        payment = db.scalars(select(Payment)).one()
        assert payment.status == "paid" and payment.user_id is None
        db.delete(payment)
        db.commit()


# --- AI limits --------------------------------------------------------------------------------


def test_the_shared_day_has_an_end(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "gemini_requests_per_day", 2)
    llm._take_turn(True)
    llm._take_turn(False)
    with pytest.raises(llm.DailyLimitReached):
        llm._take_turn(True)
    assert llm.used_today() == 2


def test_busy_students_leave_something_for_the_others(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "_generate", lambda *_: None)
    settings = get_settings()
    monkeypatch.setattr(settings, "gemini_requests_per_day", 10)
    monkeypatch.setattr(settings, "llm_fair_share", 1)
    busy, quiet = uuid.uuid4(), uuid.uuid4()
    for _ in range(3):
        llm.ask(busy, "i", "m", llm.Line)
    get_redis().set(llm._today(), 5)
    with pytest.raises(llm.DailyLimitReached):
        llm.ask(busy, "i", "m", llm.Line)
    llm.ask(quiet, "i", "m", llm.Line)


def test_waiting_students_go_before_background_work(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [60_000.0]
    monkeypatch.setattr(llm.time, "time", lambda: now[0])
    monkeypatch.setattr(llm.time, "sleep", lambda s: now.__setitem__(0, now[0] + s))
    monkeypatch.setattr(get_settings(), "gemini_requests_per_minute", 6)
    llm._take_turn(False)
    llm._take_turn(False)
    assert now[0] == 60_000
    for _ in range(4):
        llm._take_turn(True)
    with pytest.raises(llm.LlmUnavailable):
        llm._take_turn(True)
    llm._take_turn(False)
    assert now[0] >= 60_060  # it waited for the next minute
    now[0] = 120_000
    monkeypatch.setattr(get_settings(), "gemini_requests_per_minute", 9)
    for _ in range(2):
        llm._take_turn(False, llm._KEPT_FREE_BY_READING)
    assert now[0] == 120_000
    llm._take_turn(False, llm._KEPT_FREE_BY_READING)
    assert now[0] >= 120_060  # handwriting leaves most of the minute to topic maps and tests


def test_permission_for_a_paid_key_does_not_cover_a_free_one(
    student: Student, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = uuid.UUID(student.get("me").json()["id"])
    allow = {"course_llm": True, "handwriting_llm": False, "model_training": True}
    monkeypatch.setattr(get_settings(), "gemini_paid", True)
    assert not student.put("me/consents", json=allow).json()["free_key"]
    monkeypatch.setattr(get_settings(), "gemini_paid", False)
    given = student.get("me/consents").json()
    assert not given["course_llm"] and given["model_training"]
    assert student.put("me/consents", json=allow).json()["course_llm"]
    monkeypatch.setattr(get_settings(), "gemini_paid", True)
    with Session(get_engine()) as db:
        act_as(db, user)
        assert "course_llm" in consents.active(db, user)
        assert len(db.scalars(select(Consent).where(Consent.withdrawn_at.is_(None))).all()) == 2


# --- Running the site -------------------------------------------------------------------------


@pytest.fixture
def boss(new_student, capsys) -> Student:  # type: ignore[no-untyped-def]
    found = new_student()
    admin.main(["make-admin", found.email])
    return found


def test_only_an_administrator_sees_the_admin_page(boss: Student, student: Student) -> None:
    assert student.get("admin/overview").status_code == 404
    assert student.get("admin/accounts").status_code == 404
    page = boss.get("admin/overview").json()
    assert page["students"] == 2 and page["active_today"] == 2
    assert any("no backup" in p for p in page["problems"])
    found = boss.get("admin/accounts", params={"q": student.email[:6].upper()}).json()
    assert [a["email"] for a in found["items"]] == [student.email]
    assert boss.get("admin/accounts", params={"q": "%"}).json()["total"] == 0


def test_closing_an_account(boss: Student, student: Student) -> None:
    path = f"admin/accounts/{student.get('me').json()['id']}"
    assert boss.patch(path, json={"closed": True}).json()["closed_at"]
    assert student.get("me").json()["error"]["code"] == "account_closed"
    assert student.post("auth/refresh").status_code == 401
    log_in = {"email": student.email, "password": PASSWORD}
    assert Student().post("auth/login", json=log_in).status_code == 403
    assert boss.patch(path, json={"closed": False}).json()["closed_at"] is None
    assert student.get("me").status_code == 200
    mine = f"admin/accounts/{boss.get('me').json()['id']}"
    assert boss.patch(mine, json={"closed": True}).status_code == 409
    assert boss.patch(f"admin/accounts/{uuid.uuid4()}", json={"closed": True}).status_code == 404


def test_days_can_be_added_by_hand(
    boss: Student, student: Student, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "price_pkr", 500)
    path = f"admin/accounts/{student.get('me').json()['id']}"
    boss.patch(path, json={"add_days": 30})
    assert access_days(student) == pytest.approx(37, abs=0.01)
    assert boss.get("me").json()["access_until"] is None  # who runs the site needs no pass


def test_the_operator_is_told_once(post, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(get_settings(), "alert_email", "me@example.com")
    monkeypatch.setattr(operations, "problems", lambda: ["The disk is full."])
    operations.watch()
    operations.watch()
    assert len(post) == 1 and "The disk is full." in post[0].get_content()
    assert Student().get("health").json() == {"status": "ok", "worker": "ok"}


def test_server_errors_are_counted(boss: Student, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_: object) -> None:
        raise RuntimeError

    monkeypatch.setattr(operations, "overview", broken)
    assert boss.get("admin/overview").status_code == 500
    monkeypatch.undo()
    assert boss.get("admin/overview").json()["days"][0]["counts"]["server_errors"] == 1


def test_an_email_address_cannot_add_lines(post) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ValueError, match="newline|linefeed"):
        mail.send("a@b.example\nBcc: c@d.example", "S", "T")
