"""Messages inside the app. Each has a key, so the same thing is never announced twice."""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.models import NoticeType, Notification


def add(
    db: Session,
    user_id: uuid.UUID,
    course_id: uuid.UUID,
    kind: NoticeType,
    about: object,
    body: str,
    page: str,
) -> None:
    db.execute(
        insert(Notification)
        .values(
            id=uuid.uuid4(),
            user_id=user_id,
            course_id=course_id,
            type=kind,
            key=f"{kind}:{about}"[:120],
            body=body[:300],
            path=f"/courses/{course_id}/{page}",
        )
        .on_conflict_do_nothing(index_elements=["user_id", "key"])
    )


def newest(db: Session, user_id: uuid.UUID, limit: int = 50) -> Sequence[Notification]:
    return db.scalars(
        select(Notification)
        .where(Notification.user_id == user_id)
        .order_by(Notification.created_at.desc())
        .limit(limit)
    ).all()


def mark_read(db: Session, user_id: uuid.UUID, notice_id: uuid.UUID | None = None) -> int:
    """One message, or all of them. Returns how many exist, so a wrong ID can be refused."""
    mine = [Notification.user_id == user_id]
    if notice_id:
        mine.append(Notification.id == notice_id)
    found = len(db.scalars(select(Notification.id).where(*mine)).all())
    db.execute(
        update(Notification)
        .where(*mine, Notification.read_at.is_(None))
        .values(read_at=datetime.now(UTC))
    )
    return found
