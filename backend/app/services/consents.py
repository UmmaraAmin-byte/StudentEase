import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Consent, Purpose


def active(db: Session, user_id: uuid.UUID) -> set[Purpose]:
    return set(
        db.scalars(
            select(Consent.purpose).where(
                Consent.user_id == user_id, Consent.withdrawn_at.is_(None)
            )
        )
    )


def update(db: Session, user_id: uuid.UUID, wanted: dict[Purpose, bool]) -> None:
    given = active(db, user_id)
    for purpose, allow in wanted.items():
        if allow and purpose not in given:
            db.add(Consent(user_id=user_id, purpose=purpose))
        elif not allow and purpose in given:
            row = db.scalars(
                select(Consent).where(
                    Consent.user_id == user_id,
                    Consent.purpose == purpose,
                    Consent.withdrawn_at.is_(None),
                )
            ).one()
            row.withdrawn_at = datetime.now(UTC)
    db.flush()
