"""What happens to answers and questions when the document behind them changes."""

import uuid

from sqlalchemy import delete, exists, update
from sqlalchemy.orm import Session

from app.db.models import AssessmentItem, AssignmentSource, Citation, Question


def forget(
    db: Session, user_id: uuid.UUID, material_id: uuid.UUID, page_no: int | None = None
) -> None:
    """Questions that were never asked go. Test results stay, but lose the quote."""
    about = [Question.user_id == user_id, Question.material_id == material_id]
    cited = [Citation.user_id == user_id, Citation.material_id == material_id]
    used = [AssignmentSource.user_id == user_id, AssignmentSource.material_id == material_id]
    if page_no is not None:
        used.append(AssignmentSource.page_no == page_no)
        about.append(Question.page_no == page_no)
        cited.append(Citation.page_no == page_no)
    unasked = ~exists().where(AssessmentItem.question_id == Question.id)
    keep = {"synchronize_session": False}
    db.execute(delete(Question).where(*about, unasked), execution_options=keep)
    db.execute(
        update(Question).where(*about).values(quote="", material_id=None), execution_options=keep
    )
    db.execute(delete(Citation).where(*cited), execution_options=keep)
    db.execute(delete(AssignmentSource).where(*used), execution_options=keep)
