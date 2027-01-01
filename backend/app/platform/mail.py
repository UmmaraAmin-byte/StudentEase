"""Sends plain text emails through any SMTP account."""

import smtplib
import ssl
from email.message import EmailMessage

from app.config import get_settings


def is_configured() -> bool:
    settings = get_settings()
    return bool(settings.smtp_host and settings.mail_from)


def send(to: str, subject: str, text: str) -> None:
    settings = get_settings()
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = settings.mail_from, to, subject
    message.set_content(text)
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
        server.send_message(message)
