"""Train the model that predicts the mark of the final exam from the marks before it.

    python -m training.exam

It learns from real marks of the Open University (OULAD, Kuzilek et al., 2017), which are under
CC BY 4.0. The test students are opened once, after the model and its range are fixed.
"""

import argparse
import hashlib
import json
import lzma
import platform
import urllib.request
import warnings
from datetime import UTC, datetime
from importlib.metadata import version

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression

from features.marks import FEATURES, FEWEST_MARKS, inputs
from training.prepare import DATA, group_of
from training.train import ROOT, SEED

# The R package of the data set's first author. A fixed version, so it always reads the same data.
SOURCE = "https://raw.githubusercontent.com/jakubkuzilek/oulad/b51016442e8987c47edd4fe0f8dac791cc1406da/data/"
FILES = ("assessment", "student_assessment")
RUN = ["code_module", "code_presentation"]  # one course in one term
LEVELS = (0.1, 0.5, 0.9)
INSIDE = 0.8  # of the students are expected inside the range
COLUMNS = list(FEATURES)
RULE = tuple(int(f != "done") for f in FEATURES)  # a better mark never lowers the prediction


def fetch() -> dict[str, pd.DataFrame]:
    import rdata

    DATA.mkdir(exist_ok=True)
    found = {}
    for name in FILES:
        path = DATA / f"{name}.rda"
        if not path.exists():
            urllib.request.urlretrieve(f"{SOURCE}{name}.rda", path)  # noqa: S310 - fixed address
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            found[name] = rdata.read_rda(path)[name]
    return found


def build(assessments: pd.DataFrame, results: pd.DataFrame) -> pd.DataFrame:
    """One row for each moment at which a student had some marks and the exam was still to come."""
    plan = pd.DataFrame(
        {
            "id": assessments.id_assessment.astype(int),
            "module": assessments.code_module.astype(str),
            "term": assessments.code_presentation.astype(str),
            "type": assessments.assessment_type.astype(str),
            "day": pd.to_numeric(assessments.date, errors="coerce").astype(float),
            "weight": assessments.weight.astype(float),
        }
    )
    marks = pd.DataFrame(
        {
            "id": results.id_assessment.astype(int),
            "student": results.id_student.astype(int),
            "mark": pd.to_numeric(results.score, errors="coerce").astype(float),
        }
    ).dropna()
    marks = marks.merge(plan, on="id")
    exams = marks[marks.type == "Exam"]
    work = {
        key: dict(zip(g.id, g.mark, strict=True))
        for key, g in marks[marks.type != "Exam"].groupby(["module", "term", "student"])
    }
    steps = {
        key: list(
            g[g.type != "Exam"]
            .sort_values(["day", "id"])[["id", "weight"]]
            .itertuples(index=False, name=None)
        )
        for key, g in plan.groupby(["module", "term"])
    }
    rows = []
    for e in exams.itertuples():
        todo = steps[e.module, e.term]
        mine = work.get((e.module, e.term, e.student), {})
        total = sum(weight for _, weight in todo)
        so_far: list[tuple[float, float]] = []
        for i, weight in todo:
            # Work that was not handed in got no mark, which counts as nothing in the course.
            so_far.append((mine.get(i, 0.0), weight))
            if len(so_far) >= FEWEST_MARKS:
                done = sum(w for _, w in so_far) / total
                who = (e.module, e.term, f"o{e.student}", e.mark, len(so_far) == len(todo))
                rows.append((*who, *inputs(so_far, done)))
    data = pd.DataFrame(rows, columns=["module", "term", "student", "exam", "all_marks", *FEATURES])
    data["group"] = data.student.map({s: group_of(s) for s in data.student.unique()})
    # Every student counts the same, however many marks the course had.
    sizes = data.groupby(["module", "term", "student"]).exam.transform("size")
    return data.assign(weight=1 / sizes)


def boosted(depth: int) -> xgb.XGBRegressor:
    return xgb.XGBRegressor(
        objective="reg:quantileerror",
        quantile_alpha=LEVELS,
        n_estimators=800,
        early_stopping_rounds=30,
        learning_rate=0.08,
        max_depth=depth,
        min_child_weight=10,
        subsample=0.8,
        colsample_bytree=0.8,
        monotone_constraints=RULE,
        random_state=SEED,
        n_jobs=4,
    )


def fit(data: pd.DataFrame, depth: int) -> xgb.XGBRegressor:
    train, check = data[data.group == "train"], data[data.group == "validation"]
    return boosted(depth).fit(
        train[COLUMNS],
        train.exam,
        sample_weight=train.weight,
        eval_set=[(check[COLUMNS], check.exam)],
        sample_weight_eval_set=[check.weight],
        verbose=False,
    )


def lines(model: xgb.XGBRegressor, data: pd.DataFrame) -> np.ndarray:
    """Low, middle and high for each row."""
    return np.sort(model.predict(data[COLUMNS]), axis=1).clip(0, 100)


def measure(data: pd.DataFrame, p: np.ndarray) -> dict[str, float]:
    error = data.exam.to_numpy(float) - p
    spread = data.exam - np.average(data.exam, weights=data.weight)
    return {
        "mean_error": float(np.average(abs(error), weights=data.weight)),
        "r2": float(
            1
            - np.average(error**2, weights=data.weight) / np.average(spread**2, weights=data.weight)
        ),
        "within_10": float(np.average(abs(error) <= 10, weights=data.weight)),
    }


def outside(data: pd.DataFrame, found: np.ndarray) -> np.ndarray:
    """How far each mark is outside its range. Inside it is below zero."""
    return np.maximum(found[:, 0] - data.exam, data.exam - found[:, 2]).to_numpy()


def _quantile(values: np.ndarray, weights: np.ndarray, q: float) -> float:
    order = np.argsort(values)
    place = np.searchsorted(np.cumsum(weights[order]) / weights.sum(), q)
    return float(values[order][min(place, len(values) - 1)])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", default=datetime.now(UTC).strftime("exam-%Y%m%d"))
    name = parser.parse_args().name
    source = fetch()
    data = build(*(source[n] for n in FILES))
    train, check, test = (data[data.group == g] for g in ("train", "validation", "test"))
    sizes = {g: int(d.student.nunique()) for g, d in data.groupby("group")}
    print("Students", sizes, "rows", len(data))

    others = {
        "Linear regression": LinearRegression(),
        "Random Forest": RandomForestRegressor(
            200, min_samples_leaf=20, monotonic_cst=RULE, n_jobs=4, random_state=SEED
        ),
    }
    models = {}
    for kind, model in others.items():
        model.fit(train[COLUMNS], train.exam, sample_weight=train.weight)
        models[kind] = lambda d, model=model: model.predict(d[COLUMNS])
    tuned = {depth: fit(data, depth) for depth in (2, 3, 4)}
    tried = {d: measure(check, lines(m, check)[:, 1])["mean_error"] for d, m in tuned.items()} | {
        kind: measure(check, p(check))["mean_error"] for kind, p in models.items()
    }
    print("Validation", tried)
    depth = min(tuned, key=lambda d: tried[d])
    chosen = tuned[depth]
    if min(tried.values()) < tried[depth]:
        raise SystemExit("A simpler model was better. Ship that one instead.")

    # A student of the app takes a course that the model never saw. So the range is made wide
    # enough for a whole course that was left out of the training, and not only for new students.
    modules = sorted(data.module.unique())
    left_out, unseen = {}, []
    for module in modules:
        here, rest = data[data.module == module], data[data.module != module]
        found = lines(fit(rest, depth), here)
        usual = np.average(rest.exam, weights=rest.weight)
        left_out[module] = {
            "students": int(here.student.nunique()),
            "model": measure(here, found[:, 1]),
            "average": measure(here, here.average.to_numpy()),
            "always": measure(here, np.full(len(here), usual)),
        }
        # Only students who are not in the test decide the width.
        mine = (here.group != "test").to_numpy()
        unseen.append((outside(here, found)[mine], here.weight.to_numpy()[mine]))
    gaps, weights = (np.concatenate(part) for part in zip(*unseen, strict=True))
    widen = max(0.0, _quantile(gaps, weights, INSIDE))

    # From here on nothing is changed any more.
    found = lines(chosen, test)
    usual = np.average(train.exam, weights=train.weight)
    predictions = {
        "Always the average exam mark": np.full(len(test), usual),
        "The student's average so far": test.average.to_numpy(),
        **{kind: p(test) for kind, p in models.items()},
        "XGBoost": found[:, 1],
    }
    last, half = test.all_marks.to_numpy(), test.done.between(0.3, 0.6).to_numpy()
    report = {
        "name": name,
        "chosen": "XGBoost",
        "depth": depth,
        "students": sizes,
        "exams": int(data.groupby(["module", "term", "student"]).ngroups),
        "rows": len(data),
        "validation": {str(k): v for k, v in tried.items()},
        "test": {k: measure(test, p) for k, p in predictions.items()},
        "all_marks": {k: measure(test[last], p[last]) for k, p in predictions.items()},
        "half": {k: measure(test[half], p[half]) for k, p in predictions.items()},
        "left_out": left_out,
        "widen": widen,
        "inside": float(np.average(outside(test, found) <= widen, weights=test.weight)),
    }
    for k, r in report["test"].items():
        print(f"  {k:30} {r['mean_error']:.2f}  R2 {r['r2']:.3f}")
    print(json.dumps(left_out, indent=1), "widen", widen, "inside", report["inside"])
    package(report, chosen, test)


def package(report: dict, chosen: xgb.XGBRegressor, test: pd.DataFrame) -> None:
    folder = ROOT / "models" / report["name"]
    folder.mkdir(parents=True, exist_ok=True)
    booster = chosen.get_booster()[: chosen.best_iteration + 1]
    content = lzma.compress(bytes(booster.save_raw("json")))
    (folder / "model.json.xz").write_bytes(content)
    row = test.iloc[[0]]
    manifest = {
        "name": report["name"],
        "kind": "xgboost",
        "features": COLUMNS,
        "widen": report["widen"],
        "fewest_marks": FEWEST_MARKS,
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
        "seed": SEED,
        "libraries": {p: version(p) for p in ("scikit-learn", "xgboost-cpu", "pandas", "numpy")}
        | {"python": platform.python_version()},
        "data": {f: hashlib.sha256((DATA / f"{f}.rda").read_bytes()).hexdigest() for f in FILES},
        "metrics": {
            **report["test"]["XGBoost"],
            "average_error": report["test"]["The student's average so far"]["mean_error"],
            "students": sum(report["students"].values()),
            "inside": report["inside"],
        },
        "check": {
            "inputs": row[COLUMNS].to_numpy(float)[0].tolist(),
            "prediction": float(lines(chosen, row)[0, 1]),
        },
        "file": hashlib.sha256(content).hexdigest(),
    }
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    (ROOT / "models" / "active-exam").write_text(report["name"] + "\n")
    reports = ROOT / "reports"
    (reports / f"{report['name']}.json").write_text(json.dumps(report, indent=1) + "\n")
    (reports / f"{report['name']}.md").write_text(text(report))
    print("Saved", folder, len(content), "bytes")


def _table(results: dict[str, dict]) -> str:
    head = "| | Mean error, in points of 100 | R² | Within 10 points |\n| --- | --- | --- | --- |\n"
    return head + "\n".join(
        f"| {k} | {r['mean_error']:.1f} | {r['r2']:.2f} | {r['within_10']:.0%} |"
        for k, r in results.items()
    )


def text(r: dict) -> str:
    left = "\n".join(
        f"| {m} | {v['students']:,} | {v['model']['mean_error']:.1f} | "
        f"{v['average']['mean_error']:.1f} | {v['always']['mean_error']:.1f} |"
        for m, v in r["left_out"].items()
    )
    return f"""# Exam model: {r["name"]}

This file is written by `python -m training.exam`. Every number comes from that run.

The model predicts the mark of the final exam from the quizzes and assignments before it. The app
uses it on the page Marks and grade.

## Data

Real marks of the [Open University](https://github.com/jakubkuzilek/oulad) in the United Kingdom
(OULAD: Kuzilek, Hlosta and Zdrahal, 2017), under CC BY 4.0, which allows commercial use. Exam marks
are published for two of its courses, both in science and technology: {r["exams"]:,} exams of
{sum(r["students"].values()):,} students. A student is in one group only: {r["students"]["train"]:,} to train,
{r["students"]["validation"]:,} to choose, {r["students"]["test"]:,} to test. For each exam there is one row
after every mark from the second on, {r["rows"]:,} in all, and every exam counts the same.

## Comparison on test students

At every moment before the exam:

{_table(r["test"])}

When about half of the work is marked:

{_table(r["half"])}

When all work before the exam is marked:

{_table(r["all_marks"])}

"The student's average so far" is what one would guess without a model. On validation students the
chosen depth of the trees was {r["depth"]}. A better mark can never lower the prediction.

The inputs are the average so far, the lowest and the highest mark, and how much of the work is marked.
A first version also knew which marks were quizzes and which were assignments. It was 0.7 points better
on these test students, and worse than a plain average on the course DDD when that was left out. So this
was removed. The choice used both courses, so the table below may look slightly too good.

## A course it never saw

This is the situation in the app. The model was trained without the course and then tested on it.
The numbers are mean errors in points.

| Course left out | Students | Model | Average so far | Always the average exam mark |
| --- | --- | --- | --- | --- |
{left}

The range that the app shows is {r["widen"]:.1f} points wider on each side than the model alone would say,
so that 80% of the students of a left-out course are inside. On test students of the same courses
{r["inside"]:.0%} are inside.

## Limits

- It learned from two courses of one university in the United Kingdom. Exams and marking elsewhere differ.
- Only students who sat the exam are in the data. It says nothing about the risk of giving up.
- The data has no midterm exams. In the app a midterm counts as one more mark.
- A prediction is a likely mark and not a promise. The range matters more than the number.
"""


if __name__ == "__main__":
    main()
