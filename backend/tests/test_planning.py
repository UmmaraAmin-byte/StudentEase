"""The rules of a study plan, with no database and no LLM."""

import uuid
from datetime import date, timedelta
from itertools import pairwise

import pytest

from app.db.models import Activity
from app.services.planning import (
    Fact,
    Task,
    build,
    priorities,
    revision_days,
    share_changed,
    shares,
)

TODAY = date(2027, 1, 10)
A, B, C, D = (uuid.UUID(int=i) for i in range(1, 5))


def fact(topic: uuid.UUID, mastery: float | None = 0.5, **over: object) -> Fact:
    values = {"name": f"T{topic.int}", "parent": None, "share": None, "answers": 5}
    return Fact(id=topic, mastery=mastery, **(values | {"has_material": True} | over))


def plan(facts: list[Fact], days: int = 30, minutes: int = 60, goal: float = 0.8, **over: object):  # type: ignore[no-untyped-def]
    exam = TODAY + timedelta(days=days)
    free = {TODAY + timedelta(days=i): minutes for i in range(days)}
    return build(TODAY, exam, free, facts, over.pop("links", []), goal, **over)


def test_priority_follows_the_formula_by_hand() -> None:
    facts = [fact(A, 0.3, share=20), fact(B, 0.6, share=50), fact(C, 0.9, share=30)]
    found = priorities(facts, [(B, C)], 0.8)
    assert found == {
        B: pytest.approx(0.5 * 0.2 * 1.25),
        A: pytest.approx(0.2 * 0.5),
        C: 0,
    }
    assert list(found) == [B, A, C]


def test_a_lower_prediction_raises_the_priority() -> None:
    before = priorities([fact(A, 0.6), fact(B, 0.5)], [], 0.8)
    after = priorities([fact(A, 0.3), fact(B, 0.5)], [], 0.8)
    assert list(before) == [B, A] and list(after) == [A, B]
    assert after[A] > before[A]


def test_an_unknown_topic_counts_as_not_known() -> None:
    assert list(priorities([fact(A, 0.1), fact(B, None)], [], 0.8)) == [B, A]


def test_shares_go_to_the_parts_of_a_chapter() -> None:
    facts = [fact(A, share=60), fact(B, parent=A), fact(C, parent=A, share=20), fact(D, share=40)]
    assert shares(facts) == {B: pytest.approx(0.4), C: pytest.approx(0.2), D: pytest.approx(0.4)}
    assert shares([fact(A, share=80), fact(B), fact(C)])[B] == pytest.approx(0.1)
    assert shares([fact(A), fact(B)]) == {A: 0.5, B: 0.5}
    assert shares([fact(A, share=0), fact(B, share=0)]) == {A: 0.5, B: 0.5}


@pytest.mark.parametrize("minutes", [15, 25, 40, 60, 120, 400])
@pytest.mark.parametrize("days", [1, 2, 6, 30, 200])
def test_no_day_passes_its_free_minutes(minutes: int, days: int) -> None:
    topics = [fact(uuid.UUID(int=i), 0.1 * (i % 8)) for i in range(1, 25)]
    exam = TODAY + timedelta(days=days)
    free = {TODAY + timedelta(days=i): minutes if i % 3 else minutes // 2 for i in range(days)}
    made = build(TODAY, exam, free, topics, [], 0.8)
    used: dict[date, int] = {}
    for t in made.tasks:
        assert TODAY <= t.due < exam
        used[t.due] = used.get(t.due, 0) + t.minutes
    assert used or max(free.values()) < 10
    assert all(used[d] <= free[d] for d in used)


def test_different_results_give_different_plans() -> None:
    first = plan([fact(A, 0.2), fact(B, 0.7)]).tasks
    second = plan([fact(A, 0.7), fact(B, 0.2)]).tasks

    def minutes(tasks: list[Task], topic: uuid.UUID) -> int:
        return sum(t.minutes for t in tasks if t.topic == topic and t.activity != "revise")

    assert minutes(first, A) > minutes(first, B)
    assert minutes(second, B) > minutes(second, A)
    assert first[0].topic == A and second[0].topic == B


def test_what_is_needed_first_is_learned_first() -> None:
    made = plan([fact(A, 0.6, share=10), fact(B, 0.1, share=90)], links=[(A, B)]).tasks
    assert made[0].topic == A


def test_links_in_a_circle_do_no_harm() -> None:
    made = plan([fact(A), fact(B)], links=[(A, B), (B, A)])
    assert {t.topic for t in made.tasks} == {A, B, None}


def test_revision_days_shorten_as_the_exam_approaches() -> None:
    def gaps(days: int) -> list[int]:
        return [i for _, i in revision_days(TODAY, TODAY + timedelta(days=days))]

    assert gaps(30) == [1, 3, 7, 14]
    assert gaps(10) == [1, 2, 4, 9]
    assert gaps(4) == [1, 2, 3]
    assert gaps(2) == [1] and gaps(1) == []
    for longer, shorter in pairwise([gaps(d) for d in (30, 12, 10, 8, 6)]):
        assert max(shorter) <= max(longer)


def test_revision_comes_after_learning_and_before_the_exam() -> None:
    made = plan([fact(A, 0.4)])
    learned = max(t.due for t in made.tasks if t.topic and t.activity != Activity.revise)
    revisions = [t for t in made.tasks if t.activity == Activity.revise]
    assert [t.interval for t in revisions] == [1, 3, 7, 14]
    assert all(t.due > learned for t in revisions)


def test_a_topic_is_never_revised_twice_on_one_day() -> None:
    """Found with the sample data: on full days, several revisions moved to the same free day."""
    topics = [fact(uuid.UUID(int=i), 0.5 + i / 100) for i in range(1, 9)]
    for days, minutes in ((9, 120), (16, 60), (24, 30)):
        made = plan(topics, days=days, minutes=minutes)
        revisions = [(t.topic, t.due) for t in made.tasks if t.activity == Activity.revise]
        assert revisions and len(revisions) == len(set(revisions))


def test_topics_that_do_not_fit_are_named() -> None:
    topics = [fact(uuid.UUID(int=i), 0.1, share=30 - i) for i in range(1, 25)]
    made = plan(topics, days=3, minutes=60)
    placed = {t.topic for t in made.tasks if t.topic}
    assert set(made.left_out) | placed == {t.id for t in topics}
    assert topics[0].id in placed and topics[-1].id in made.left_out


def test_a_known_topic_is_only_revised() -> None:
    made = plan([fact(A, 0.9), fact(B, 0.3)])
    assert {t.activity for t in made.tasks if t.topic == A} == {Activity.revise}


def test_no_practice_without_material() -> None:
    made = plan([fact(A, 0.3, has_material=False)])
    kinds = {t.activity for t in made.tasks if t.topic}
    assert Activity.practice not in kinds and Activity.read in kinds


def test_the_agent_chooses_how_a_topic_starts() -> None:
    made = plan([fact(A, 0.3)], activities={A: Activity.practice})
    assert Activity.read not in {t.activity for t in made.tasks}


def test_a_mock_exam_comes_near_the_end() -> None:
    made = plan([fact(A)], days=30)
    [mock] = [t for t in made.tasks if t.activity == Activity.mock]
    assert mock.topic is None and mock.due == TODAY + timedelta(days=27)


def test_the_size_of_a_change() -> None:
    old = [Task(A, Activity.read, TODAY + timedelta(days=i), 30) for i in range(8)]
    assert share_changed(old, old) == 0
    assert share_changed(old, old[:-1]) == pytest.approx(1 / 8)
    moved = [*old[:-2], Task(A, Activity.read, TODAY + timedelta(days=20), 30)]
    assert share_changed(old, moved) == pytest.approx(2 / 8)
