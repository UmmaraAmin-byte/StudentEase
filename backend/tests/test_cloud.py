"""Email on Streamlit Community Cloud: two settings are enough, and wrong ones do no harm."""

import os
import smtplib
import sys
import types
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.config import get_settings
from app.platform import mail

sys.path.insert(0, str(Path(__file__).parents[2] / "cloud"))

import examready_cloud as cloud  # noqa: E402

GMAIL = {"SMTP_USER": "someone@gmail.com", "SMTP_PASSWORD": "abcd efgh ijkl mnop"}


class Gmail:
    """Answers like Gmail. The real one is not reachable from a test."""

    problem: Exception | None = None
    seen: tuple[object, ...] = ()

    def __init__(self, host: str, port: int, timeout: int) -> None:
        self.address = host, port

    def __enter__(self) -> "Gmail":
        return self

    def __exit__(self, *_: object) -> None: ...

    def starttls(self, context: object) -> None: ...

    def login(self, user: str, password: str) -> None:
        if Gmail.problem:
            raise Gmail.problem
        Gmail.seen = (*self.address, user, password)


@pytest.fixture(autouse=True)
def _host(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    before = dict(os.environ)
    monkeypatch.setattr(smtplib, "SMTP", Gmail)
    monkeypatch.setattr(cloud.time, "sleep", lambda _: None)
    Gmail.problem, Gmail.seen = None, ()
    yield
    os.environ.clear()
    os.environ.update(before)
    get_settings.cache_clear()


def start(monkeypatch: pytest.MonkeyPatch, secrets: dict[str, str]) -> None:
    given = types.SimpleNamespace(secrets=types.SimpleNamespace(to_dict=lambda: secrets))
    monkeypatch.setitem(sys.modules, "streamlit", given)
    monkeypatch.setattr(cloud, "DEFAULTS", {})
    cloud._settings()
    get_settings.cache_clear()
    cloud._check_mail()


def test_a_gmail_address_and_an_app_password_are_enough(monkeypatch: pytest.MonkeyPatch) -> None:
    start(monkeypatch, GMAIL)
    assert Gmail.seen == ("smtp.gmail.com", 587, "someone@gmail.com", "abcdefghijklmnop")
    assert mail.is_configured()
    assert get_settings().mail_from == "ExamReady <someone@gmail.com>"


@pytest.mark.parametrize(
    "problem", [smtplib.SMTPAuthenticationError(535, b"no"), TimeoutError(), UnicodeError()]
)
def test_an_account_that_does_not_work_turns_email_off(
    monkeypatch: pytest.MonkeyPatch, problem: Exception
) -> None:
    Gmail.problem = problem
    start(monkeypatch, GMAIL)
    assert not mail.is_configured()
    assert os.environ["SMTP_HOST"] == ""  # the workers read this


def test_without_settings_nothing_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    start(monkeypatch, {})
    assert not mail.is_configured() and not Gmail.seen
