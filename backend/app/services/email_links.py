"""Links sent by email: to confirm an address, and to choose a new password."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import EmailLink, LinkPurpose, User
from app.errors import AppError
from app.platform import mail, security

LASTS = {LinkPurpose.confirm: timedelta(days=3), LinkPurpose.reset: timedelta(hours=1)}
SUBJECT = {
    LinkPurpose.confirm: "Confirm your email for ExamReady",
    LinkPurpose.reset: "Choose a new password for ExamReady",
}
TEXT = {
    LinkPurpose.confirm: """Hello {name},

open this link to confirm your email address:

{link}

It works for 3 days. If you did not create an account, ignore this email.
""",
    LinkPurpose.reset: """Hello {name},

open this link to choose a new password:

{link}

It works once, for 1 hour. If you did not ask for it, ignore this email. Your password stays.
""",
}

# A free host sleeps when nobody visits it. Only its first page can wake it, so a link fails then.
ASLEEP = """
If the page does not open, ExamReady is asleep. Open {site}, wait until you see ExamReady,
and then open the link above again.
"""


def create(db: Session, user_id: uuid.UUID, purpose: LinkPurpose) -> str:
    """Older links of the same kind stop working."""
    _end_all(db, user_id, purpose)
    token, token_hash = security.new_refresh_token()
    expires = datetime.now(UTC) + LASTS[purpose]
    db.add(EmailLink(user_id=user_id, purpose=purpose, token_hash=token_hash, expires_at=expires))
    db.flush()
    # The part after # never reaches a server, so the token is in no log.
    return f"{get_settings().public_url.rstrip('/')}/{purpose.value}#{token}"


def send(db: Session, user: User, purpose: LinkPurpose) -> None:
    link = create(db, user.id, purpose)
    # Saved first, so that the link works as soon as the email arrives.
    db.commit()
    text = TEXT[purpose].format(name=user.full_name, link=link)
    settings = get_settings()
    if settings.path_prefix:
        text += ASLEEP.format(site=settings.public_url.split(settings.path_prefix)[0])
    mail.send(user.email, SUBJECT[purpose], text)


def use(db: Session, token: str, purpose: LinkPurpose) -> User:
    link = db.scalar(
        select(EmailLink)
        .where(EmailLink.token_hash == security.hash_token(token), EmailLink.purpose == purpose)
        .with_for_update()
    )
    if link is None or link.used_at or link.expires_at <= datetime.now(UTC):
        raise AppError(410, "link_expired", "This link is no longer valid. Ask for a new one.")
    _end_all(db, link.user_id, purpose)
    user = db.get_one(User, link.user_id)
    # Either link proves that the address is theirs.
    user.email_confirmed_at = user.email_confirmed_at or datetime.now(UTC)
    return user


def _end_all(db: Session, user_id: uuid.UUID, purpose: LinkPurpose) -> None:
    db.execute(
        update(EmailLink)
        .where(
            EmailLink.user_id == user_id,
            EmailLink.purpose == purpose,
            EmailLink.used_at.is_(None),
        )
        .values(used_at=datetime.now(UTC))
    )
