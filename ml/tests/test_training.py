"""The data split and the inputs never leak an answer. Uses small made-up data."""

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("sklearn")

from features.history import FEATURES
from training import difficulty, prepare, train


def answers() -> pd.DataFrame:
    random = np.random.default_rng(1)
    rows = [
        {
            "student": f"u{s}",
            "question": f"q{random.integers(30)}",
            "topic": f"t{random.integers(4)}",
            "level": 1,
            "is_correct": bool(random.integers(2)),
            "seconds": 10.0,
            "kind": 1,
            "at": float(i // 2),
        }
        for s in range(12)
        for i in range(20)
    ]
    return pd.DataFrame(rows).assign(group=lambda d: d.student.map(prepare.group_of))


def test_a_student_is_always_in_the_same_single_group():
    data = answers()
    assert data.groupby("student").group.nunique().max() == 1
    train.check_splits(data)
    mixed = data.copy()
    mixed.loc[0, "group"] = "test" if mixed.group[0] != "test" else "train"
    with pytest.raises(SystemExit):
        train.check_splits(mixed)
    share = pd.Series([prepare.group_of(f"s{i}") for i in range(4000)]).value_counts(normalize=True)
    assert share["train"] == pytest.approx(0.7, abs=0.03)
    assert share["test"] == pytest.approx(0.2, abs=0.03)


def test_an_answer_changes_no_input_at_the_same_time_or_before():
    data = answers()
    before = prepare.build_inputs(data)
    for i in (0, 7, 100, 238):
        changed = data.copy()
        changed.loc[i, "is_correct"] = not changed.is_correct[i]
        after = prepare.build_inputs(changed)
        different = np.flatnonzero((before != after).any(1))
        later = (data.student == data.student[i]) & (data["at"] > data["at"][i])
        assert set(different) <= set(np.flatnonzero(later))


def test_levels_come_from_training_students_only():
    data = pd.concat([answers()] * 10, ignore_index=True)
    levels = prepare.find_levels(data, "question")
    changed = data.copy()
    others = changed.group != "train"
    changed.loc[others, "is_correct"] = ~changed.is_correct[others]
    assert levels and prepare.find_levels(changed, "question") == levels


def test_training_twice_gives_the_same_model():
    data = pd.DataFrame(prepare.build_inputs(answers()), columns=list(FEATURES))
    data["is_correct"] = answers().is_correct
    first, second = (train.boosted(3).fit(data, data).predict(data) for _ in range(2))
    assert (first == second).all()


def test_the_same_passage_in_both_groups_is_refused():
    rows = pd.DataFrame({"text": ["a"], "passage": ["p"], "level": ["high"]})
    with pytest.raises(SystemExit):
        difficulty.compare(rows, rows, ["high"])
