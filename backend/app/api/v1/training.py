"""What the prediction model has learned, and from how many students. Nobody sees another's data."""

from fastapi import APIRouter

from app.api.deps import CurrentUser, Db
from app.api.v1.schemas import ModelPage, PracticeTrainingIn, RealTest, TrainingRunOut
from app.db.models import Purpose
from app.platform import rate_limit
from app.services import consents, mastery, training

router = APIRouter(tags=["training"])
PRACTICE_PER_WINDOW = 6


@router.get("/model")
def read_model(user: CurrentUser, db: Db) -> ModelPage:
    base = test = run = None
    try:
        base = mastery.base_model()
        run = mastery.learned(db, base)
        test = RealTest.model_validate(training.real_test())
    except mastery.PredictionUnavailable:
        pass  # the page says so, and still shows the trainings
    now = training.shared(db)
    practice = training.runs(db, practice=True, count=1)
    return ModelPage(
        base=base.name if base else None,
        metrics=base.metrics if base else {},
        test=test,
        learned_from=run.students if run else None,
        allowed=Purpose.model_training in consents.active(db, user.id),
        own_answers=training.own_answers(db, user.id),
        students=now.students,
        answers=now.answers,
        students_needed=training.FEWEST_STUDENTS,
        answers_needed=training.FEWEST_ANSWERS,
        runs=[TrainingRunOut.model_validate(r) for r in training.runs(db, practice=False)],
        practice=TrainingRunOut.model_validate(practice[0]) if practice else None,
    )


@router.post("/model/practice", status_code=202)
def train_on_made_up_class(body: PracticeTrainingIn, user: CurrentUser, db: Db) -> TrainingRunOut:
    """A real training on invented students. Its result is shown and never used."""
    rate_limit.limit("practice_training", str(user.id), PRACTICE_PER_WINDOW)
    return TrainingRunOut.model_validate(training.start_practice(db, body.students))
