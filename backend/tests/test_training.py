"""The model learns from the students who allow it, and only a proven gain changes estimates."""

import json
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import TrainingInteraction, TrainingRun, TrainingStatus
from app.db.session import get_engine
from app.services import mastery, training
from app.workers import tasks
from tests.conftest import Predictor, Student
from tests.test_assessments import course, examiner  # noqa: F401 - fixtures
from tests.test_mastery import quiz, read

SCORE = {"brier": 0.2, "roc_auc": 0.7, "accuracy": 0.7, "expected": 0.6, "happened": 0.6}
ALLOW = {"handwriting_llm": False, "course_llm": True, "model_training": True}


class Trainer(Predictor):
    """Stands in for the training, which has its own tests in ml."""

    def __init__(self) -> None:
        super().__init__()
        self.better = True
        self.taught: list[dict] = []
        self.broken = False

    def __call__(
        self, method: str, path: str, body: dict | None = None, timeout: float = 10
    ) -> dict:
        if path in ("/learn", "/learn/practice"):
            if self.broken:
                raise mastery.PredictionUnavailable("ReadTimeout")
            self.taught.append(body)
            made_up = path.endswith("practice")
            students = body["students"] if made_up else len(body["students"])
            return {
                "students": students,
                "answers": 900 if made_up else sum(len(s) for s in body["students"]),
                "rounds": 7,
                "before": SCORE,
                "after": SCORE | {"brier": 0.18},
                "gain": {"value": 0.02, "low": 0.01, "high": 0.03},
                "better": self.better,
                "curve": [{"round": 1, "seen": 0.6, "unseen": 0.6}],
                "inputs": {"slowness": 1.0},
                "trees": f"trees-{len(self.taught)}",
            }
        if path == "/learn/test":
            steps = [{"students": 30, **SCORE}]
            return {"tested_students": 4, "tested_answers": 9, "before": SCORE, "steps": steps}
        return super().__call__(method, path, body)


@pytest.fixture
def trainer(monkeypatch: pytest.MonkeyPatch) -> Trainer:
    fake = Trainer()
    monkeypatch.setattr(mastery, "call", fake)
    return fake


def add_class(students: int, answers: int) -> list[uuid.UUID]:
    keys = [uuid.uuid4() for _ in range(students)]
    with Session(get_engine()) as db:
        for key in keys:
            for i in range(answers):
                db.add(
                    TrainingInteraction(
                        student_key=key, position=i, topic_key="t", type="mcq", level="medium",
                        is_correct=i % 2 == 0, seconds=9, days_before=0,
                    )
                )  # fmt: skip
        db.commit()
    return keys


def runs() -> list[TrainingRun]:
    with Session(get_engine()) as db:
        return list(db.scalars(select(TrainingRun).order_by(TrainingRun.created_at)))


def page(student: Student) -> dict:
    r = student.get("model")
    assert r.status_code == 200, r.text
    return r.json()


def test_a_small_class_teaches_nothing(student, trainer) -> None:  # type: ignore[no-untyped-def]
    add_class(training.FEWEST_STUDENTS - 1, 50)
    add_class(5, training.FEWEST_EACH - 1)  # these students answered too little to count
    tasks.check_training.delay()
    assert runs() == [] and trainer.taught == []
    seen = page(student)
    assert (seen["students"], seen["learned_from"]) == (training.FEWEST_STUDENTS - 1, None)


def test_a_proven_gain_changes_the_estimates_of_everyone(student, course, trainer) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    quiz(student, course, [True] * 4)
    assert read(student, course)["model"] == "test-model"
    add_class(20, 30)
    tasks.check_training.delay()
    (run,) = runs()
    assert (run.students, run.answers, run.used) == (20, 600, True)
    # Nobody had to take another test for the new estimates.
    assert read(student, course)["model"] == "test-model-plus-20-students"
    assert trainer.requests[-1]["learned"] == "trees-1"
    assert page(student)["learned_from"] == 20


def test_without_a_gain_the_tested_model_stays(student, course, trainer) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    trainer.better = False
    add_class(20, 30)
    quiz(student, course, [True] * 4)
    tasks.check_training.delay()
    assert [r.used for r in runs()] == [False]
    assert read(student, course)["model"] == "test-model"
    assert trainer.requests[-1]["learned"] is None


def test_it_trains_again_only_when_there_is_something_new(trainer) -> None:  # type: ignore[no-untyped-def]
    add_class(20, 30)
    for _ in range(3):
        tasks.check_training.delay()
    assert len(runs()) == 1
    add_class(1, 30)  # 5% more
    tasks.check_training.delay()
    assert len(runs()) == 1
    add_class(1, 30)
    tasks.check_training.delay()
    assert [r.students for r in runs()] == [20, 22]
    trainer.name = "newer-model"  # what was learned fits only the model it started from
    tasks.check_training.delay()
    assert [r.base for r in runs()] == ["test-model", "test-model", "newer-model"]


def test_what_was_taken_back_is_forgotten(student, course, trainer) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    quiz(student, course, [True] * 8)
    add_class(19, 30)
    # Allowing it shares the earlier answers at once, and this student is the twentieth.
    student.put("me/consents", json=ALLOW)
    assert [(r.students, r.used) for r in runs()] == [(20, True)]
    assert page(student)["own_answers"] == 8
    assert read(student, course)["model"] == "test-model-plus-20-students"
    student.put("me/consents", json=ALLOW | {"model_training": False})
    # 19 are too few to train again, so the tested model is used as it was.
    assert [r.used for r in runs()] == [True, False]
    assert len(trainer.taught) == 1
    assert read(student, course)["model"] == "test-model"
    seen = page(student)
    assert (seen["allowed"], seen["own_answers"], seen["learned_from"]) == (False, 0, None)


def test_the_training_learns_nothing_about_who(student, course, trainer) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    quiz(student, course, [True, False, True, True, True])
    keys = add_class(19, 30)
    student.put("me/consents", json=ALLOW)
    me = student.get("me").json()
    sent = json.dumps(trainer.taught)
    for private in (me["id"], me["email"], me["full_name"], course, "Unit", str(keys[0])):
        assert private not in sent


def test_a_failed_training_changes_nothing(student, course, trainer) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    add_class(20, 30)
    tasks.check_training.delay()
    trainer.broken = True
    add_class(20, 30)
    with Session(get_engine()) as db, pytest.raises(mastery.PredictionUnavailable):
        training.train_if_due(db)
    assert [r.status for r in runs()] == [TrainingStatus.finished, TrainingStatus.failed]
    assert page(student)["learned_from"] == 20
    trainer.broken = False
    tasks.check_training.delay()
    assert page(student)["learned_from"] == 40


def test_a_made_up_class_is_shown_and_never_used(student, course, trainer) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    r = student.post("model/practice", json={"students": 60})
    assert r.status_code == 202
    seen = page(student)
    assert seen["practice"]["status"] == "finished" and seen["practice"]["students"] == 60
    assert seen["practice"]["result"]["after"]["brier"] == 0.18
    assert (seen["practice"]["used"], seen["runs"], seen["learned_from"]) == (False, [], None)
    quiz(student, course, [True] * 4)
    assert read(student, course)["model"] == "test-model"
    assert student.post("model/practice", json={"students": 5000}).status_code == 422


def test_one_practice_at_a_time_and_not_too_many(student, trainer, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(tasks.practice_training, "delay", lambda *_: None)
    assert student.post("model/practice", json={"students": 15}).json()["status"] == "running"
    assert student.post("model/practice", json={"students": 15}).status_code == 409
    for _ in range(4):
        student.post("model/practice", json={"students": 15})
    assert student.post("model/practice", json={"students": 15}).status_code == 429


def test_the_page_opens_while_the_service_is_down(student, trainer) -> None:  # type: ignore[no-untyped-def]
    trainer.down = True
    trainer.broken = True
    seen = page(student)
    assert (seen["base"], seen["test"], seen["learned_from"]) == (None, None, None)
    assert student.post("model/practice", json={"students": 15}).status_code == 503
