"""Who may use the parts that cost money: uploads and AI.

Everything a student already has stays open to them, and so do the export and the deletion.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Role, User
from app.errors import AppError
from app.platform import mail

# Change it together with the text in frontend/src/features/legal. Everyone is then asked again.
TERMS_VERSION = "2027-01-01"


def until(user: User) -> datetime | None:
    """The end of the trial or paid time. None if the app is free, or for an administrator."""
    settings = get_settings()
    if not settings.price_pkr or user.role == Role.admin:
        return None
    trial = user.created_at + timedelta(days=settings.trial_days)
    return max(trial, user.paid_until) if user.paid_until else trial


def terms_accepted(user: User) -> bool:
    return user.terms_version == TERMS_VERSION


def must_confirm_email(user: User) -> bool:
    return mail.is_configured() and user.email_confirmed_at is None


def require(db: Session, user_id: uuid.UUID) -> None:
    user = db.get_one(User, user_id)
    if not terms_accepted(user):
        raise AppError(409, "terms_needed", "Accept the terms of use first")
    if must_confirm_email(user):
        raise AppError(409, "email_not_confirmed", "Confirm your email address first")
    end = until(user)
    if end and end <= datetime.now(UTC):
        raise AppError(402, "pass_needed", "Your access has ended. Buy a pass to go on.")


def accept_terms(user: User) -> None:
    user.terms_version = TERMS_VERSION
    user.terms_accepted_at = datetime.now(UTC)


def add_days(user: User, days: int) -> None:
    """Time that is left is kept."""
    start = max(until(user) or datetime.now(UTC), datetime.now(UTC))
    user.paid_until = start + timedelta(days=days)
