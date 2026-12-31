"""Predictions of what the student knows: which answers count, and what is stored and shown."""

import json
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Confidence, MarkedBy, ModelVersion, TrainingInteraction
from app.db.session import get_engine
from app.services import mastery
from app.workers import tasks
from tests.conftest import Predictor, Student
from tests.test_assessments import (  # noqa: F401 - fixtures
    begin,
    course,
    examiner,
    play,
    put,
)


def quiz(student: Student, course: str, right: list[bool], **over: object) -> list[dict]:  # noqa: F811
    body = {"mode": "quiz", "level": "medium", "question_count": max(3, len(right))} | over
    test = begin(student, course, **body)
    seen = play(student, test, right)
    student.post(f"assessments/{test['id']}/submit")
    return seen


def read(student: Student, course: str) -> dict:  # noqa: F811
    r = student.get(f"courses/{course}/mastery")
    assert r.status_code == 200
    return r.json() | {t["name"]: t for t in r.json()["topics"]}


def test_a_finished_quiz_changes_the_prediction(student, course, predictor) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    assert read(student, course)["Unit testing"]["now"] is None
    seen = quiz(student, course, [True] * 4)
    after = read(student, course)
    on_unit = sum(s["topic"] == "Unit testing" for s in seen)
    now = after["Unit testing"]["now"]
    assert now["answers_used"] == on_unit
    assert now["probability"] == pytest.approx((on_unit + 1) / (on_unit + 2))
    assert (after["model"], after["outdated"]) == (Predictor.name, False)
    assert len(after["Unit testing"]["history"]) == 1
    # No answers here, so the number is only a guess from the other topics.
    assert after["Empty"]["enough"] is False and after["Empty"]["history"] == []


def test_five_answers_are_needed_for_a_number(student, course) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    quiz(student, course, [True] * 8)
    assert read(student, course)["Unit testing"]["enough"] is False
    quiz(student, course, [True] * 4)
    unit = read(student, course)["Unit testing"]
    assert unit["enough"] is True and unit["now"]["answers_used"] == 6
    assert [h["answers_used"] for h in unit["history"]] == [4, 6]


def test_running_the_job_twice_changes_nothing(student, course) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    quiz(student, course, [True, False, True])
    before = read(student, course)["topics"]
    tasks.update_mastery.delay(student.get("me").json()["id"], course)
    again = read(student, course)["topics"]
    for a, b in zip(before, again, strict=True):
        assert a["history"] == b["history"]
        assert a["now"]["probability"] == b["now"]["probability"]


def test_the_last_value_stays_while_the_service_is_down(student, course, predictor) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    quiz(student, course, [True] * 3)
    before = read(student, course)
    predictor.down = True
    seen = quiz(student, course, [False] * 3)
    assert len(seen) == 3  # the student still gets the result
    after = read(student, course)
    assert after["topics"] == before["topics"] and after["outdated"] is True
    predictor.down = False
    tasks.update_mastery.delay(student.get("me").json()["id"], course)
    assert read(student, course)["outdated"] is False


def test_the_service_learns_nothing_about_who_or_what(student, course, predictor) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    seen = quiz(student, course, [True, False, True])
    me = student.get("me").json()
    sent = json.dumps(predictor.requests)
    for private in (me["id"], me["email"], me["full_name"], course, seen[0]["body"], "Unit"):
        assert private not in sent


@pytest.mark.parametrize(
    "marks,by,confidence,ms,expected",
    [
        (4, MarkedBy.key, None, 900, True),
        (0, MarkedBy.key, None, 900, False),
        (3, MarkedBy.ai, Confidence.high, 900, True),
        (2, MarkedBy.ai, Confidence.high, 900, False),
        (4, MarkedBy.ai, Confidence.medium, 900, None),
        (0, MarkedBy.empty, None, 900, False),
        (0, MarkedBy.empty, None, 0, None),
        (None, None, None, 900, None),
    ],
)
def test_which_answers_count(marks, by, confidence, ms, expected) -> None:  # type: ignore[no-untyped-def]
    question = mastery.Question(max_marks=4)
    answer = mastery.Answer(marks=marks, marked_by=by, confidence=confidence, response_ms=ms)
    assert mastery.judge(question, answer) is expected


def test_a_strange_reply_is_not_stored(student, course, monkeypatch) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    normal = Predictor()

    def wrong(method: str, path: str, body: dict | None = None) -> dict:
        reply = normal(method, path, body)
        if "topics" in reply:
            reply["topics"][0]["topic"] = str(uuid.uuid4())
        return reply

    monkeypatch.setattr(mastery, "_call", wrong)
    quiz(student, course, [True] * 3)
    assert read(student, course)["Unit testing"]["now"] is None


def test_every_prediction_names_its_model(student, course, predictor) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    quiz(student, course, [True] * 3)
    predictor.name = "newer-model"
    quiz(student, course, [True] * 3)
    assert read(student, course)["model"] == "newer-model"
    with Session(get_engine()) as db:
        assert set(db.scalars(select(ModelVersion.name))) == {"test-model", "newer-model"}


# --- Training --------------------------------------------------------------------------


def shared() -> list[TrainingInteraction]:
    with Session(get_engine()) as db:
        query = select(TrainingInteraction).order_by(TrainingInteraction.position)
        return list(db.scalars(query))


def test_answers_are_kept_for_training_only_with_permission(student, course) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    quiz(student, course, [True, False, True])
    assert shared() == []
    given = {"handwriting_llm": False, "course_llm": True}
    student.put("me/consents", json=given | {"model_training": True})
    quiz(student, course, [True, True, False])
    rows = shared()
    assert [r.is_correct for r in rows] == [True, False, True, True, True, False]
    me = student.get("me").json()["id"]
    assert me not in {str(v) for r in rows for v in vars(r).values()}
    student.put("me/consents", json=given | {"model_training": False})
    assert shared() == []


def test_estimated_marks_are_never_used_for_training(student, course) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    given = {"handwriting_llm": False, "course_llm": True, "model_training": True}
    student.put("me/consents", json=given)
    test = begin(student, course, mode="mock", types=["short"], minutes=5)
    put(student, test, test["questions"][0], "good good", 1000)
    student.post(f"assessments/{test['id']}/submit")
    assert student.get(f"assessments/{test['id']}").json()["stage"] == "finished"
    assert shared() == []
