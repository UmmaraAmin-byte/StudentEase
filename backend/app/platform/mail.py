"""Sends plain text emails through any SMTP account."""

import smtplib
import ssl
from collections.abc import Iterator
from contextlib import contextmanager
from email.message import EmailMessage

from app.config import get_settings


def is_configured() -> bool:
    settings = get_settings()
    return bool(settings.smtp_host and settings.mail_from)


def send(to: str, subject: str, text: str) -> None:
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = get_settings().mail_from, to, subject
    message.set_content(text)
    with _account() as server:
        server.send_message(message)


def check() -> None:
    """Logs in without sending anything. Raises an OSError if the account does not work."""
    with _account():
        pass


@contextmanager
def _account() -> Iterator[smtplib.SMTP]:
    settings = get_settings()
    context = ssl.create_default_context()
    if settings.smtp_encrypted and settings.smtp_port == 465:
        server: smtplib.SMTP = smtplib.SMTP_SSL(
            settings.smtp_host, settings.smtp_port, timeout=20, context=context
        )
    else:
        server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20)
    with server:
        if settings.smtp_encrypted and settings.smtp_port != 465:
            server.starttls(context=context)
        if settings.smtp_user:
            server.login(settings.smtp_user, settings.smtp_password.get_secret_value())
        yield server
