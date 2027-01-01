import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import RefreshToken, User
from app.errors import AppError
from app.platform import security
from app.services import access

CLOSED = "This account was closed. Write to the operator of this site."


def register(db: Session, *, email: str, password: str, full_name: str, time_zone: str) -> User:
    if not get_settings().signups_open:
        raise AppError(403, "signups_closed", "New accounts are closed at the moment")
    user = User(
        email=email.lower(),
        password_hash=security.hash_password(password),
        full_name=full_name,
        time_zone=time_zone,
    )
    access.accept_terms(user)  # the request is refused without it
    try:
        with db.begin_nested():
            db.add(user)
    except IntegrityError:
        message = "An account with this email already exists"
        raise AppError(409, "email_taken", message, {"email": message}) from None
    return user


def log_in(db: Session, *, email: str, password: str) -> User:
    user = db.scalar(select(User).where(User.email == email.lower()))
    if not security.check_password(password, user.password_hash if user else None) or not user:
        raise AppError(401, "wrong_login", "Email or password is incorrect")
    if user.closed_at:
        raise AppError(403, "account_closed", CLOSED)
    return user


def set_password(db: Session, user: User, password: str) -> None:
    """Every session ends, because someone else may hold one."""
    user.password_hash = security.hash_password(password)
    end_sessions(db, user.id)


def end_sessions(db: Session, user_id: uuid.UUID) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


def issue_refresh_token(db: Session, user_id: uuid.UUID, family_id: uuid.UUID | None = None) -> str:
    token, token_hash = security.new_refresh_token()
    db.add(
        RefreshToken(
            user_id=user_id,
            family_id=family_id or uuid.uuid4(),
            token_hash=token_hash,
            expires_at=datetime.now(UTC) + timedelta(days=get_settings().refresh_token_days),
        )
    )
    return token


def rotate(db: Session, token: str) -> tuple[uuid.UUID, str] | None:
    """Swap a refresh token for a new one. Returns None if the session is not valid.

    It returns instead of raising, because ending a stolen session must be saved
    and an exception would roll it back.
    """
    now = datetime.now(UTC)
    row = db.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == security.hash_token(token))
        .with_for_update()
    )
    if row is None or row.revoked_at or row.expires_at <= now:
        return None
    if row.used_at:
        _revoke_family(db, row.family_id)
        return None
    row.used_at = now
    return row.user_id, issue_refresh_token(db, row.user_id, row.family_id)


def log_out(db: Session, token: str) -> None:
    family_id = db.scalar(
        select(RefreshToken.family_id).where(RefreshToken.token_hash == security.hash_token(token))
    )
    if family_id:
        _revoke_family(db, family_id)


def _revoke_family(db: Session, family_id: uuid.UUID) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
