"""Wrong answers and sentences from the notes come back at growing intervals."""

import uuid
from datetime import date, timedelta

import pytest
from sqlalchemy import select, update

from app.db.models import Answer, CardState, User
from app.services import cards, plans
from tests.conftest import Student
from tests.test_assessments import begin, course, database, examiner, play  # noqa: F401 - fixtures


@pytest.fixture
def practised(student: Student, course: str) -> str:  # noqa: F811
    """A quiz with one right and two wrong answers."""
    test = begin(student, course, mode="quiz", level="easy", question_count=3)
    play(student, test, [True, False, False])
    return course


def deck(student: Student, course: str) -> dict:  # noqa: F811
    r = student.get(f"courses/{course}/cards")
    assert r.status_code == 200, r.text
    return r.json()


def answer(student: Student, course: str, card: dict, right: bool) -> date:  # noqa: F811
    names = ("question_id",) if card["question_id"] else ("topic_id", "chunk_id")
    r = student.post(f"courses/{course}/cards", json={n: card[n] for n in names} | {"right": right})
    assert r.status_code == 200, r.text
    return date.fromisoformat(r.json()["due_on"])


def today(student: Student) -> date:
    with database(student) as db:
        return plans.local(db.scalars(select(User).where(User.email == student.email)).one())


def make_due(student: Student) -> None:
    with database(student) as db:
        db.execute(update(CardState).values(due_on=today(student)))
        db.commit()


def test_wrong_answers_and_notes_become_cards(student, practised) -> None:  # type: ignore[no-untyped-def]
    found = deck(student, practised)
    wrong = [c for c in found["today"] if c["question_id"]]
    notes = [c for c in found["today"] if not c["question_id"]]
    assert (len(wrong), len(notes), found["waiting"], found["total"]) == (2, 2, 4, 4)
    assert found["today"][:2] == wrong  # mistakes come before new sentences
    card = wrong[0]
    assert card["options"][int(card["key"])] == card["answer"] == "Right"
    assert card["given"].startswith("Wrong") and card["misconception"].startswith("Mistake")
    for note in notes:
        assert note["front"] == "c" and note["answer"] == note["source"]["quote"]
    assert len(student.get(f"courses/{practised}/mistakes").json()) == 2
    [line] = student.get("me/cards").json()
    assert (line["course_id"], line["waiting"]) == (practised, 4)


def test_the_pause_grows_with_right_answers_and_starts_again_after_a_wrong_one(
    student, practised
) -> None:  # type: ignore[no-untyped-def]
    day = today(student)
    card = deck(student, practised)["today"][0]
    for pause in (1, 3, 7, 14, 30, 30):
        assert answer(student, practised, card, True) == day + timedelta(days=pause)
        # A second answer on the same day changes nothing.
        assert answer(student, practised, card, False) == day + timedelta(days=pause)
        make_due(student)
    assert deck(student, practised)["learned"] == 1
    assert answer(student, practised, card, False) == day + timedelta(days=1)
    after = deck(student, practised)
    assert after["learned"] == 0 and after["waiting"] == 3
    assert all(c["question_id"] != card["question_id"] for c in after["today"])


def test_everything_comes_back_before_the_exam() -> None:
    day = date(2027, 1, 1)
    assert cards._next_day(day, 4, day + timedelta(days=10)) == day + timedelta(days=9)
    assert cards._next_day(day, 2, day + timedelta(days=10)) == day + timedelta(days=3)
    assert cards._next_day(day, 2, day - timedelta(days=10)) == day + timedelta(days=3)


def test_only_some_new_sentences_start_each_day(student, practised, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(cards, "NEW_NOTES_A_DAY", 1)
    [note] = [c for c in deck(student, practised)["today"] if not c["question_id"]]
    answer(student, practised, note, True)
    assert all(c["question_id"] for c in deck(student, practised)["today"])


def test_a_review_does_not_change_answers_or_estimates(student, practised, predictor) -> None:  # type: ignore[no-untyped-def]
    before = student.get(f"courses/{practised}/mastery").json()
    asked = len(predictor.requests)
    with database(student) as db:
        answers = len(db.scalars(select(Answer)).all())
    for card in deck(student, practised)["today"]:
        answer(student, practised, card, True)
    assert deck(student, practised)["waiting"] == 0 and student.get("me/cards").json() == []
    assert student.get(f"courses/{practised}/mastery").json() == before
    assert len(predictor.requests) == asked
    with database(student) as db:
        assert len(db.scalars(select(Answer)).all()) == answers


def test_unknown_cards_are_refused(student, practised) -> None:  # type: ignore[no-untyped-def]
    url, one = f"courses/{practised}/cards", str(uuid.uuid4())
    for body, status in (
        ({"question_id": one, "right": True}, 404),
        ({"topic_id": one, "chunk_id": one, "right": True}, 404),
        ({"topic_id": one, "right": True}, 422),
        ({"question_id": one, "topic_id": one, "chunk_id": one, "right": True}, 422),
    ):
        assert student.post(url, json=body).status_code == status


def test_cards_of_a_deleted_document_disappear(student, practised) -> None:  # type: ignore[no-untyped-def]
    for card in deck(student, practised)["today"]:
        answer(student, practised, card, False)
    make_due(student)
    for m in student.get(f"courses/{practised}/materials").json()["items"]:
        assert student.delete(f"materials/{m['id']}").status_code == 204
    left = deck(student, practised)["today"]
    # A wrong answer stays, as in the test result, but without its source.
    assert len(left) == 2 and all(c["question_id"] and c["source"] is None for c in left)
