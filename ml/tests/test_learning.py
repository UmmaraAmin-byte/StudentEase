"""Learning from the app's own students, and the exam model."""

import base64
import json
import lzma
import shutil

import numpy as np
import pytest
from fastapi.testclient import TestClient

from features import marks
from features.history import FEATURES, History
from service import learn, practice
from service.app import MODELS, app, exam_package, package
from service.model import BadPackage, ExamPackage, chance

client = TestClient(app)


@pytest.fixture(scope="module")
def lesson() -> dict:
    return learn.learn(practice.students(60, 1), package.margin)


def test_a_class_makes_predictions_for_other_students_better(lesson: dict):
    assert lesson["better"] and lesson["gain"]["low"] > 0
    others = learn.table(practice.students(150, 2), package.margin)
    before = learn.score(others.right, chance(others.margin))
    after = learn.score(
        others.right, chance(learn.correct(lesson["trees"], others.rows, others.margin))
    )
    # What was promised from students left out of the training comes true for new ones.
    assert before["brier"] - after["brier"] > 0.5 * lesson["gain"]["value"] > 0
    assert abs(after["expected"] - after["happened"]) < abs(before["expected"] - before["happened"])


def test_answers_by_chance_teach_nothing():
    random = np.random.default_rng(5)
    students = practice.students(40, 3)
    margins = learn.table(students, package.margin).margin
    # Every answer comes out exactly as often as the tested model expects, so it has no error.
    right = iter(random.random(len(margins)) < chance(margins))
    data = learn.table(students, package.margin)
    data.right = np.array([float(next(right)) for _ in margins])
    assert not learn.learn_from(data)["better"]


def test_the_same_class_gives_the_same_model(lesson: dict):
    assert learn.learn(practice.students(60, 1), package.margin) == lesson


def test_no_row_knows_its_own_answer():
    (one,) = practice.students(1, 4)
    rows = learn.table([one], package.margin).rows
    for i in (0, 9, 20):
        other = [*one]
        other[i] = learn.Answered(**{**vars(one[i]), "right": not one[i].right})
        assert (learn.table([other], package.margin).rows[: i + 1] == rows[: i + 1]).all()


def test_a_right_answer_is_still_never_worse(lesson: dict):
    for pattern in ("", "1", "0", "0101", "111111", "1100101101"):
        found = []
        for last in (True, False):
            h = History()
            for i, c in enumerate([*(c == "1" for c in pattern), last]):
                h.add("a", c, 20, "mcq", i * 60)
            found.append(package.mastery(h, ["a"], 5000, lesson["trees"])[0].probability)
        assert found[0] >= found[1]


def test_the_service_uses_what_was_learned(lesson: dict):
    answers = [
        {"topic": "a", "right": i % 2 == 0, "seconds": 90, "kind": "mcq", "at": i * 60}
        for i in range(8)
    ]
    body = {"answers": answers, "topics": ["a", "b"], "at": 1000}
    plain = client.post("/predict/mastery", json=body).json()
    taught = client.post("/predict/mastery", json=body | {"learned": lesson["trees"]}).json()
    assert plain["topics"][0]["probability"] != taught["topics"][0]["probability"]
    for t in taught["topics"]:
        assert 0 <= t["low"] <= t["probability"] <= t["high"] <= 1
    # The request before left nothing behind.
    assert client.post("/predict/mastery", json=body).json() == plain


def test_training_over_http():
    students = [[vars(a) for a in one] for one in practice.students(20, 6)]
    r = client.post("/learn", json={"students": students})
    assert r.status_code == 200, r.text
    assert r.json()["students"] == 20 and r.json()["curve"][0]["round"] == 1
    assert json.loads(lzma.decompress(base64.b64decode(r.json()["trees"])))
    assert client.post("/learn", json={"students": students[:3]}).status_code == 422
    assert client.post("/learn/practice", json={"students": 15, "seed": 1}).status_code == 200
    test = client.get("/learn/test").json()
    assert test["model"] == package.name  # otherwise run training/learning.py again
    assert len(FEATURES) >= len(package.manifest["features"])


# --- The exam model --------------------------------------------------------------------


def test_the_inputs_of_the_exam_model():
    found = marks.inputs([(50, 10), (100, 30)], 0.4)
    assert dict(zip(marks.FEATURES, found, strict=True)) == {
        "average": 87.5, "lowest": 50, "highest": 100, "done": 0.4,
    }  # fmt: skip
    assert marks.inputs([(50, 0), (100, 0)], 1)[0] == 75


def test_a_better_mark_never_lowers_the_exam():
    random = np.random.default_rng(1)
    for _ in range(300):
        given = [(float(m), 1.0) for m in random.integers(0, 100, random.integers(2, 9))]
        i = random.integers(len(given))
        better = [(m + (100 - m) * random.random() * (k == i), w) for k, (m, w) in enumerate(given)]
        a, b = (exam_package.predict(g, 0.6) for g in (given, better))
        assert b[0] >= a[0]
        assert 0 <= a[1] <= a[0] <= a[2] <= 100


def test_the_exam_over_http():
    strong, weak = (
        client.post(
            "/predict/exam",
            json={"marks": [{"percent": p, "weight": 5}] * 4, "done": 0.5},
        ).json()
        for p in (92, 45)
    )
    assert strong["mark"] > weak["mark"] + 15
    one = {"marks": [{"percent": 50, "weight": 5}], "done": 0.1}
    assert client.post("/predict/exam", json=one).status_code == 422


def test_a_changed_exam_model_is_refused(tmp_path):
    copy = tmp_path / "m"
    shutil.copytree(MODELS / exam_package.manifest["name"], copy)
    (copy / "model.json.xz").write_bytes(b"other")
    with pytest.raises(BadPackage):
        ExamPackage(copy)


def test_the_rows_for_the_exam_model_know_only_earlier_marks():
    pd = pytest.importorskip("pandas")
    pytest.importorskip("sklearn")
    from training.exam import build

    plan = pd.DataFrame(
        {
            "id_assessment": [1, 2, 3, 9],
            "code_module": "M",
            "code_presentation": "T",
            "assessment_type": ["TMA", "CMA", "TMA", "Exam"],
            "date": [10, 20, 30, None],
            "weight": [20.0, 30.0, 50.0, 100.0],
        }
    )
    results = pd.DataFrame(
        {"id_assessment": [3, 1, 9, 1], "id_student": [7, 7, 7, 8], "score": [90, 60, 70, 80]}
    )
    rows = build(plan, results)
    # Student 8 sat no exam. Student 7 did not hand in the second work, which counts as nothing.
    assert rows.student.tolist() == ["o7", "o7"] and rows.exam.tolist() == [70, 70]
    assert rows.average.tolist() == [24, 57] and rows.done.tolist() == [0.5, 1.0]
    assert rows.all_marks.tolist() == [False, True] and rows.weight.tolist() == [0.5, 0.5]
