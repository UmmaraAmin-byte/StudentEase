import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.models import Consent, Purpose, TrainingInteraction
from app.errors import AppError
from app.platform import llm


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
            if purpose == Purpose.model_training:
                db.execute(
                    delete(TrainingInteraction).where(TrainingInteraction.student_key == row.id)
                )
    db.flush()


def require_ai(db: Session, user_id: uuid.UUID) -> None:
    if not llm.is_configured():
        raise AppError(503, "ai_not_set_up", "The AI service is not set up on this server yet")
    if Purpose.course_llm not in active(db, user_id):
        raise AppError(409, "consent_needed", "Allow AI features in your profile first")
