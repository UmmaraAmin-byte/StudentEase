import math

import pytest

from features.history import FEATURES, History


def at(inputs: list[float], name: str) -> float:
    return inputs[FEATURES.index(name)]


def test_inputs_are_counted_by_hand():
    h = History()
    for i, right in enumerate((True, True, False)):
        h.add("a", right, 10, "mcq", i * 86_400)
    h.add("b", False, 10, "mcq", 3 * 86_400)
    x = h.inputs("a", 2, 5 * 86_400)
    assert at(x, "attempts") == math.log1p(3)
    assert at(x, "correct") == math.log1p(2)
    assert at(x, "success_rate") == 3 / 5
    assert at(x, "overall_rate") == 3 / 6
    assert at(x, "gap_days") == math.log1p(3)
    assert at(x, "level") == 2
    assert at(x, "is_new_topic") == 0


def test_a_new_topic_starts_from_the_overall_rate():
    h = History()
    h.add("a", True, None, "mcq", 0)
    x = h.inputs("b", 1, 1)
    assert at(x, "success_rate") == at(x, "overall_rate") == 2 / 3
    assert at(x, "is_new_topic") == 1


def test_inputs_never_see_the_answer_that_they_predict():
    right, wrong = History(), History()
    for h in (right, wrong):
        h.add("a", True, 5, "mcq", 0)
    before = right.inputs("a", 1, 10), wrong.inputs("a", 1, 10)
    right.add("a", True, 5, "mcq", 10)
    wrong.add("a", False, 5, "mcq", 10)
    assert before[0] == before[1]
    assert right.inputs("a", 1, 11) != wrong.inputs("a", 1, 11)


def test_slowness_compares_a_student_with_themselves():
    h = History()
    for i in range(6):
        h.add("a", True, 10, "mcq", i)
    h.add("b", True, 40, "mcq", 7)
    assert at(h.inputs("b", 1, 8), "slowness") == pytest.approx(math.log(4))
    assert at(h.inputs("a", 1, 8), "slowness") == 0
