import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, or_, select, true
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Consent, Purpose, TrainingInteraction
from app.errors import AppError
from app.platform import llm
from app.services import access


def active(db: Session, user_id: uuid.UUID) -> set[Purpose]:
    covered = true() if get_settings().gemini_paid else Consent.free_key.is_(True)
    return set(
        db.scalars(
            select(Consent.purpose).where(
                Consent.user_id == user_id,
                Consent.withdrawn_at.is_(None),
                or_(covered, Consent.purpose == Purpose.model_training),
            )
        )
    )


def update(db: Session, user_id: uuid.UUID, wanted: dict[Purpose, bool]) -> None:
    given = active(db, user_id)
    for purpose, allow in wanted.items():
        if allow and purpose not in given:
            # One that was given for a paid key may still be there.
            _withdraw(db, user_id, purpose)
            free = not get_settings().gemini_paid
            db.add(Consent(user_id=user_id, purpose=purpose, free_key=free))
        elif not allow and purpose in given:
            row = _withdraw(db, user_id, purpose)
            if row and purpose == Purpose.model_training:
                db.execute(
                    delete(TrainingInteraction).where(TrainingInteraction.student_key == row.id)
                )
    db.flush()


def _withdraw(db: Session, user_id: uuid.UUID, purpose: Purpose) -> Consent | None:
    row = db.scalar(
        select(Consent).where(
            Consent.user_id == user_id,
            Consent.purpose == purpose,
            Consent.withdrawn_at.is_(None),
        )
    )
    if row:
        row.withdrawn_at = datetime.now(UTC)
        db.flush()
    return row


def require_ai(db: Session, user_id: uuid.UUID) -> None:
    if not llm.is_configured():
        raise AppError(503, "ai_not_set_up", "The AI service is not set up on this server yet")
    access.require(db, user_id)
    if Purpose.course_llm not in active(db, user_id):
        raise AppError(409, "consent_needed", "Allow AI features in your profile first")
