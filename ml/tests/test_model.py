"""Checks of the model that is shipped."""

import json
import shutil
import time

import pytest
from fastapi.testclient import TestClient

from features.history import History
from service.app import MODELS, active, app
from service.model import BadPackage, Package


@pytest.fixture(scope="module")
def package() -> Package:
    return active()


def test_a_reloaded_model_gives_the_same_prediction(package: Package):
    check = package.manifest["check"]
    assert package.predict([check["inputs"]])[0] == pytest.approx(check["prediction"], abs=1e-6)
    assert active().predict([check["inputs"]]) == package.predict([check["inputs"]])


def test_a_changed_file_is_refused(package: Package, tmp_path):
    copy = tmp_path / "m"
    shutil.copytree(MODELS / package.name, copy)
    file = copy / "model-00.json.xz"
    file.write_bytes((copy / "model-01.json.xz").read_bytes())
    with pytest.raises(BadPackage):
        Package(copy)


def test_other_inputs_are_refused(package: Package, tmp_path):
    copy = tmp_path / "m"
    shutil.copytree(MODELS / package.name, copy)
    manifest = json.loads((copy / "manifest.json").read_text())
    manifest["features"].reverse()
    (copy / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(BadPackage):
        Package(copy)


def played(pattern: str, last: bool | None = None) -> History:
    h = History()
    for i, c in enumerate(pattern):
        h.add("a", c == "1", 20, "mcq", i * 60)
    if last is not None:
        h.add("a", last, 20, "mcq", len(pattern) * 60)
    return h


@pytest.mark.parametrize("pattern", ["", "1", "0", "0101", "111111", "000000", "1100101101"])
def test_a_right_answer_is_never_worse_than_a_wrong_one(package: Package, pattern: str):
    right = package.mastery(played(pattern, True), ["a"], 5000)[0]
    wrong = package.mastery(played(pattern, False), ["a"], 5000)[0]
    assert right.probability >= wrong.probability


def test_a_harder_question_is_never_easier(package: Package):
    h = played("110101")
    easy, medium, hard = package.predict([h.inputs("a", level, 5000) for level in range(3)])
    assert easy > medium > hard


def test_the_range_holds_the_prediction_and_shrinks_with_evidence(package: Package):
    few = package.mastery(played("10"), ["a"], 5000)[0]
    many = package.mastery(played("10" * 15), ["a"], 5000)[0]
    for p in (few, many):
        assert 0 <= p.low <= p.probability <= p.high <= 1
    assert many.high - many.low < few.high - few.low
    assert many.enough and not few.enough


def test_the_report_has_no_sign_of_a_leak(package: Package):
    # Knowledge tracing on this data is known to reach about 0.75. Much more means a leak.
    assert 0.6 < package.manifest["metrics"]["roc_auc"] < 0.85


def test_the_service_is_fast_enough():
    client = TestClient(app)
    answers = [
        {"topic": f"t{i % 40}", "right": i % 3 > 0, "seconds": 20, "kind": "mcq", "at": i * 60}
        for i in range(500)
    ]
    body = {"answers": answers, "topics": [f"t{i}" for i in range(40)], "at": 40_000}
    times = []
    for _ in range(40):
        start = time.perf_counter()
        reply = client.post("/predict/mastery", json=body)
        times.append(time.perf_counter() - start)
    assert reply.status_code == 200
    out = reply.json()
    assert out["model"] == active().name and len(out["topics"]) == 40
    assert sorted(times)[37] < 0.2  # 95 of 100 within 200 ms


def test_the_service_names_its_model():
    out = TestClient(app).get("/model").json()
    assert out["name"] == active().name and len(out["fingerprint"]) == 64


def test_a_malformed_request_is_refused():
    bad = {"answers": [{"topic": "a"}], "topics": ["a"]}
    assert TestClient(app).post("/predict/mastery", json=bad).status_code == 422
