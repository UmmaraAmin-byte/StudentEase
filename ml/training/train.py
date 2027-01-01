"""Train and compare the models, then save the best one as a versioned package.

    python -m training.train

The test students are opened once, after the model, its settings and its calibration are fixed.
"""

import argparse
import hashlib
import json
import lzma
import platform
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from features.history import FEATURES, History
from training.prepare import DATA

ROOT = Path(__file__).parents[1]
SEED = 20260
ENSEMBLE = 20
RESAMPLES = 200
LATER = 5  # answers after a prediction that show how good it was
EVIDENCE = (0, 1, 3, 5, 10)  # lower ends of the groups of answers on a topic
# XES3G5M has no response times, so a model trained on it cannot learn what a slow answer means.
FEATURE_LIST = [f for f in FEATURES if f != "slowness"]
# More success may never lower a prediction, and a harder question may never raise it. Without this
# rule a right answer can lower a student's mastery, which nobody could explain to them.
DIRECTIONS = {
    "correct": 1,
    "incorrect": -1,
    "success_rate": 1,
    "recent_rate": 1,
    "overall_rate": 1,
    "level": -1,
}
XGB = {
    "learning_rate": 0.12,
    "subsample": 0.8,
    "colsample_bytree": 0.8,
    "min_child_weight": 200,
    "tree_method": "hist",
    "n_jobs": 4,
    "eval_metric": "logloss",
}


def constraints(features: list[str]) -> list[int]:
    return [DIRECTIONS.get(f, 0) for f in features]


def boosted(depth: int, features: list[str] = FEATURE_LIST, rule: bool = True) -> "Learner":
    directions = tuple(constraints(features)) if rule else None
    return Learner(
        xgb.XGBClassifier(
            **XGB,
            n_estimators=800,
            early_stopping_rounds=30,
            max_depth=depth,
            monotone_constraints=directions,
            random_state=SEED,
        ),
        features,
    )


def forest(leaf: int, features: list[str] = FEATURE_LIST, rule: bool = True) -> "Learner":
    return Learner(
        RandomForestClassifier(
            150,
            min_samples_leaf=leaf,
            max_samples=0.3,
            n_jobs=4,
            random_state=SEED,
            monotonic_cst=constraints(features) if rule else None,
        ),
        features,
    )


def logit(p: np.ndarray) -> np.ndarray:
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def brier(y: np.ndarray, p: np.ndarray, w: np.ndarray | None = None) -> float:
    return float(np.average((p - y) ** 2, weights=w))


def calibration_error(y: np.ndarray, p: np.ndarray) -> float:
    """The usual distance between a predicted chance and what happened, over ten equal groups."""
    order = np.argsort(p)
    groups = np.array_split(order, 10)
    return float(sum(len(g) * abs(p[g].mean() - y[g].mean()) for g in groups) / len(p))


# --- Models ----------------------------------------------------------------------------


class Average:
    """The share of right answers, for everyone or for each topic."""

    def __init__(self, by_topic: bool) -> None:
        self.by_topic = by_topic

    def fit(self, data: pd.DataFrame) -> "Average":
        self.usual = data.is_correct.mean()
        stats = data.groupby("topic").is_correct.agg(["sum", "count"])
        self.topics = (stats["sum"] + 20 * self.usual) / (stats["count"] + 20)
        return self

    def predict(self, data: pd.DataFrame) -> np.ndarray:
        if not self.by_topic:
            return np.full(len(data), self.usual)
        return data.topic.map(self.topics).fillna(self.usual).to_numpy()


class Learner:
    def __init__(self, model, features: list[str] = FEATURE_LIST) -> None:  # type: ignore[no-untyped-def]
        self.model, self.features = model, features

    def fit(self, data: pd.DataFrame, check: pd.DataFrame | None = None) -> "Learner":
        extra = {}
        if check is not None and isinstance(self.model, xgb.XGBClassifier):
            extra = {"eval_set": [(check[self.features], check.is_correct)], "verbose": False}
        self.model.fit(data[self.features], data.is_correct, **extra)
        return self

    def predict(self, data: pd.DataFrame) -> np.ndarray:
        return self.model.predict_proba(data[self.features])[:, 1]


def candidates() -> dict[str, list[Learner]]:
    """For each kind of model, the settings to choose from."""
    return {
        "Logistic regression": [
            Learner(make_pipeline(StandardScaler(), LogisticRegression(C=c, max_iter=500)))
            for c in (0.01, 1.0)
        ],
        "Random Forest": [forest(leaf) for leaf in (30, 100)],
        "XGBoost": [boosted(depth) for depth in (3, 5, 7)],
    }


# --- Measuring -------------------------------------------------------------------------


def measure(y: np.ndarray, p: np.ndarray) -> dict:
    guess = p >= 0.5
    precision, recall, f1, _ = precision_recall_fscore_support(
        y, guess, average="binary", zero_division=0
    )
    return {
        "accuracy": float((guess == y).mean()),
        "precision": float(precision),
        "recall": float(recall),
        "f1": float(f1),
        "roc_auc": float(roc_auc_score(y, p)) if len(np.unique(p)) > 1 else 0.5,
        "brier": brier(y, p),
        "calibration_error": calibration_error(y, p),
        "confusion": confusion_matrix(y, guess).tolist(),
    }


def ranges(data: pd.DataFrame, predictions: dict[str, np.ndarray]) -> dict[str, dict]:
    """95% ranges from resampling whole students, because one student's answers are related."""
    codes = data.student.astype("category").cat.codes.to_numpy()
    y = data.is_correct.to_numpy()
    random = np.random.default_rng(SEED)
    count = codes.max() + 1
    sums = {n: np.bincount(codes, (p - y) ** 2, count) for n, p in predictions.items()}
    sizes = np.bincount(codes, minlength=count)
    # ROC-AUC needs a sort each time, so it uses fine steps of the prediction instead.
    steps = {n: np.minimum((p * 1000).astype(int), 999) for n, p in predictions.items()}
    found: dict[str, dict[str, list]] = {n: {"brier": [], "roc_auc": []} for n in predictions}
    for _ in range(RESAMPLES):
        times = np.bincount(random.integers(0, count, count), minlength=count)
        w = times[codes]
        for name in predictions:
            found[name]["brier"].append((sums[name] * times).sum() / (sizes * times).sum())
            right = np.bincount(steps[name], w * y, 1000)
            wrong = np.bincount(steps[name], w * ~y, 1000)
            below = np.cumsum(wrong) - wrong / 2
            found[name]["roc_auc"].append((right * below).sum() / right.sum() / wrong.sum())
    return {
        name: {k: [float(q) for q in np.quantile(v, [0.025, 0.975])] for k, v in values.items()}
        for name, values in found.items()
    }


def hidden_spread(data: pd.DataFrame, predict) -> dict[str, dict]:  # type: ignore[no-untyped-def]
    """How far students really are from their prediction, by the number of answers on a topic.

    The next five answers on the same topic are compared with a prediction made before them.
    Part of the difference is chance, because five answers are few. That part is known, so it is
    taken away. The rest is the error of the prediction itself.
    """
    data = data.reset_index(drop=True)
    place = data.groupby(["student", "topic"]).cumcount().to_numpy()
    size = data.groupby(["student", "topic"]).is_correct.transform("size").to_numpy()
    order = np.lexsort((place, data.topic.astype("category").cat.codes, data.student))
    data, place, size = data.iloc[order].reset_index(drop=True), place[order], size[order]
    y, levels = data.is_correct.to_numpy(float), data.level.to_numpy()
    result = {}
    for low, high in zip(EVIDENCE, (*EVIDENCE[1:], 10**9), strict=True):
        start = np.flatnonzero((place == low) & (size >= low + LATER))
        if high > 10**8:
            start = np.flatnonzero((place >= low) & (place % LATER == 0) & (size >= place + LATER))
        if not len(start):
            result[str(low)] = {"spread": 0.0, "pairs": 0, "bias": 0.0}
            continue
        frozen = data.iloc[np.repeat(start, LATER)][FEATURE_LIST].copy()
        later = (start[:, None] + np.arange(LATER)).ravel()
        frozen["level"] = levels[later]
        p = predict(frozen).reshape(-1, LATER)
        seen = y[later].reshape(-1, LATER)
        gap = seen.mean(1) - p.mean(1)
        chance = (p * (1 - p)).sum(1) / LATER**2
        spread = float(np.sqrt(max(0.0, (gap**2).mean() - chance.mean())))
        result[str(low)] = {"spread": spread, "pairs": len(start), "bias": float(gap.mean())}
    return result


# --- The run ---------------------------------------------------------------------------


def check_splits(data: pd.DataFrame) -> None:
    groups = data.groupby("student").group.nunique()
    if (groups != 1).any():
        raise SystemExit("A student is in two groups")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", default=datetime.now(UTC).strftime("mastery-%Y%m%d"))
    name = parser.parse_args().name
    data = pd.read_parquet(DATA / "xes_inputs.parquet")
    check_splits(data)
    train = data[data.group == "train"]
    validation = data[data.group == "validation"]
    test = data[data.group == "test"]
    # Half of the validation students choose the model, the other half calibrate it.
    half = validation.student.map(lambda s: int(hashlib.sha256(s.encode()).hexdigest(), 16) % 2)
    choose, calibrate = validation[half == 0], validation[half == 1]

    print("Training on", len(train), "answers")
    tuned: dict[str, Learner] = {}
    tried = []
    best: dict[str, float] = {}
    for kind, options in candidates().items():
        for option in options:
            option.fit(train, choose)
            score = brier(choose.is_correct.to_numpy(), option.predict(choose))
            tried.append({"model": kind, "settings": _settings(option), "validation_brier": score})
            print(f"  {kind}: {score:.5f}", _settings(option))
            if score < best.get(kind, 1):
                tuned[kind], best[kind] = option, score
    averages = {
        "Always the average": Average(False).fit(train),
        "Average of the topic": Average(True).fit(train),
    }
    chosen = _pick(choose, tuned)
    # For comparison only: what the rule about directions costs.
    free = {
        "Random Forest, no direction rule": forest(100, rule=False).fit(train),
        "XGBoost, no direction rule": boosted(7, rule=False).fit(train, choose),
    }
    print("Chosen:", chosen)

    # Calibration: one slope and one shift, so the order of students never changes.
    raw = logit(tuned[chosen].predict(calibrate))[:, None]
    scale = LogisticRegression(C=1e6).fit(raw, calibrate.is_correct)
    slope, shift = float(scale.coef_[0, 0]), float(scale.intercept_[0])

    def calibrated(rows: pd.DataFrame) -> np.ndarray:
        return 1 / (1 + np.exp(-(slope * logit(tuned[chosen].predict(rows)) + shift)))

    spreads = hidden_spread(validation, calibrated)
    ensemble = [_resampled(tuned[chosen], train, choose, i) for i in range(ENSEMBLE)]

    # From here on nothing is changed any more.
    y = test.is_correct.to_numpy()
    predictions = {n: m.predict(test) for n, m in (averages | tuned | free).items()}
    predictions["Chosen, calibrated"] = calibrated(test)
    spans = ranges(test, predictions)
    results = {n: measure(y, p) | {"ranges": spans[n]} for n, p in predictions.items()}
    for n, r in results.items():
        print(f"  {n:24} AUC {r['roc_auc']:.4f}  Brier {r['brier']:.4f}")

    report = {
        "name": name,
        "chosen": chosen,
        "features": FEATURE_LIST,
        "data": json.loads((DATA / "prepared.json").read_text()),
        "sizes": {
            g: {"answers": len(d), "students": int(d.student.nunique())}
            for g, d in data.groupby("group")
        },
        "tried": tried,
        "test": results,
        "calibration": {"slope": slope, "shift": shift},
        "spread_validation": spreads,
        "spread_test": hidden_spread(test, calibrated),
        "curve": _curve(y, predictions["Chosen, calibrated"]),
        "by_evidence": _by_evidence(test, predictions["Chosen, calibrated"]),
        "experiments": _experiments(chosen, tuned[chosen], data, train, choose, test),
        "importance": _importance(tuned[chosen], test),
        "other_population": _other_population(calibrated),
        "libraries": {p: version(p) for p in ("scikit-learn", "xgboost-cpu", "pandas", "numpy")}
        | {"python": platform.python_version()},
        "seed": SEED,
    }
    package(name, chosen, tuned[chosen], ensemble, report)


def _settings(learner: Learner) -> dict:
    model = learner.model
    if isinstance(model, xgb.XGBClassifier):
        return {"max_depth": model.max_depth, "trees": getattr(model, "best_iteration", 0) + 1}
    if isinstance(model, RandomForestClassifier):
        return {"min_samples_leaf": model.min_samples_leaf, "trees": model.n_estimators}
    return {"C": model[-1].C}


def _pick(choose: pd.DataFrame, tuned: dict[str, Learner]) -> str:
    """The best Brier score, or a simpler model whose difference from it could be chance."""
    y = choose.is_correct.to_numpy()
    errors = {n: (m.predict(choose) - y) ** 2 for n, m in tuned.items()}
    best = min(errors, key=lambda n: errors[n].mean())
    codes = choose.student.astype("category").cat.codes.to_numpy()
    random = np.random.default_rng(SEED)
    count = codes.max() + 1
    sizes = np.bincount(codes)
    for name in tuned:  # simplest first
        if name == best:
            break
        gaps = np.bincount(codes, errors[name] - errors[best])
        times = [np.bincount(random.integers(0, count, count), minlength=count) for _ in range(500)]
        if np.quantile([(gaps * t).sum() / (sizes * t).sum() for t in times], 0.025) <= 0:
            return name
    return best


def _resampled(learner: Learner, train: pd.DataFrame, choose: pd.DataFrame, i: int) -> Learner:
    """The same model trained on students drawn again with replacement."""
    from sklearn.base import clone

    random = np.random.default_rng(SEED + i + 1)
    codes, names = pd.factorize(train.student)
    weight = np.bincount(random.integers(0, len(names), len(names)), minlength=len(names))[codes]
    rows = train.iloc[np.repeat(np.arange(len(train)), weight)]
    model = clone(learner.model)
    if isinstance(model, xgb.XGBClassifier):
        model.set_params(early_stopping_rounds=None, n_estimators=learner.model.best_iteration + 1)
    return Learner(model, learner.features).fit(rows)


def _curve(y: np.ndarray, p: np.ndarray) -> list[dict]:
    groups = np.array_split(np.argsort(p), 10)
    return [
        {"predicted": float(p[g].mean()), "observed": float(y[g].mean()), "answers": len(g)}
        for g in groups
    ]


def _by_evidence(test: pd.DataFrame, p: np.ndarray) -> list[dict]:
    """Where the model is wrong: results by the number of earlier answers on the topic."""
    counts = np.rint(np.expm1(test.attempts)).astype(int).to_numpy()
    y = test.is_correct.to_numpy()
    found = []
    for low, high in zip(EVIDENCE, (*EVIDENCE[1:], 10**9), strict=True):
        some = (counts >= low) & (counts < high)
        found.append(
            {
                "from": low,
                "answers": int(some.sum()),
                "roc_auc": float(roc_auc_score(y[some], p[some])),
                "brier": brier(y[some], p[some]),
                "calibration_error": calibration_error(y[some], p[some]),
            }
        )
    return found


def _experiments(
    chosen: str,
    model: Learner,
    data: pd.DataFrame,
    train: pd.DataFrame,
    choose: pd.DataFrame,
    test: pd.DataFrame,
) -> dict[str, dict]:
    """The same settings with some inputs removed, and a split by date."""
    from sklearn.base import clone

    def again(features: list[str], a: pd.DataFrame, b: pd.DataFrame, c: pd.DataFrame) -> dict:
        fresh = clone(model.model)
        if isinstance(fresh, xgb.XGBClassifier):
            fresh.set_params(monotone_constraints=tuple(constraints(features)))
        p = Learner(fresh, features).fit(a, b).predict(c)
        y = c.is_correct.to_numpy()
        return {"roc_auc": float(roc_auc_score(y, p)), "brier": brier(y, p), "answers": len(c)}

    past = ["attempts", "correct", "incorrect", "success_rate", "recent_rate"]
    past += ["gap_days", "is_new_topic"]
    cutoff = data["at"].quantile(0.7)
    return {
        "All inputs": again(FEATURE_LIST, train, choose, test),
        "Without question level": again(
            [f for f in FEATURE_LIST if f != "level"], train, choose, test
        ),
        "Without this student's history": again(["level"], train, choose, test),
        "Without the history on the topic": again(
            [f for f in FEATURE_LIST if f not in past], train, choose, test
        ),
        "Trained on earlier dates, tested on new students later": again(
            FEATURE_LIST,
            train[train["at"] < cutoff],
            choose[choose["at"] < cutoff],
            test[test["at"] >= cutoff],
        ),
    }


def _importance(model: Learner, test: pd.DataFrame) -> dict[str, float]:
    """How much worse the Brier score gets when one input is shuffled."""
    some = test.sample(min(60_000, len(test)), random_state=SEED)
    y = some.is_correct.to_numpy()
    base = brier(y, model.predict(some))
    random = np.random.default_rng(SEED)
    found = {}
    for feature in model.features:
        mixed = some.copy()
        mixed[feature] = random.permutation(mixed[feature].to_numpy())
        found[feature] = brier(y, model.predict(mixed)) - base
    return dict(sorted(found.items(), key=lambda x: -x[1]))


def _other_population(predict) -> dict:  # type: ignore[no-untyped-def]
    """University students. Nothing found here changes the model."""
    other = pd.read_parquet(DATA / "dbe_inputs.parquet")
    y = other.is_correct.to_numpy()
    p = predict(other)
    result = measure(y, p)
    result["average_guess_brier"] = brier(y, np.full(len(y), y.mean()))
    result["average_prediction"], result["share_right"] = float(p.mean()), float(y.mean())
    spreads = hidden_spread(other, predict)
    result["spread"] = {k: v for k, v in spreads.items() if v["pairs"]}
    # How well the same inputs could do here: fitted on one half of these students, tested on the
    # other. It is thrown away.
    half = pd.factorize(other.student)[0] % 2
    best = np.empty(len(y))
    for side in (0, 1):
        line = Learner(make_pipeline(StandardScaler(), LogisticRegression(max_iter=500)))
        best[half == side] = line.fit(other[half != side]).predict(other[half == side])
    result["fitted_here"] = {k: measure(y, best)[k] for k in ("roc_auc", "brier")}
    return result | {"answers": len(y), "students": int(other.student.nunique())}


# --- Saving ----------------------------------------------------------------------------


def package(name: str, chosen: str, model: Learner, ensemble: list[Learner], report: dict) -> None:
    """Plain JSON only. Unlike a pickle, it cannot run code when it is loaded."""
    folder = ROOT / "models" / name
    folder.mkdir(parents=True, exist_ok=True)
    kind = {"XGBoost": "xgboost", "Logistic regression": "logistic"}.get(chosen)
    if kind is None:
        raise SystemExit(f"{chosen} won. Add a way to save it before shipping it.")
    files = {}
    for i, one in enumerate([model, *ensemble]):
        file = folder / f"model-{i:02}.json.xz"
        if kind == "xgboost":
            booster = one.model.get_booster()
            best = getattr(one.model, "best_iteration", None) if i == 0 else None
            data = (booster[: best + 1] if best is not None else booster).save_raw("json")
        else:
            scaler, line = one.model[0], one.model[-1]
            weights = line.coef_[0] / scaler.scale_
            shift = line.intercept_[0] - (weights * scaler.mean_).sum()
            data = json.dumps({"weights": weights.tolist(), "shift": float(shift)}).encode()
        file.write_bytes(lzma.compress(data))
        files[file.name] = hashlib.sha256(file.read_bytes()).hexdigest()
    sample = example()
    manifest = {
        "name": name,
        "kind": kind,
        "features": FEATURE_LIST,
        "calibration": report["calibration"],
        "spread": {k: v["spread"] for k, v in report["spread_validation"].items()},
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
        "seed": SEED,
        "libraries": report["libraries"],
        "data": report["data"],
        "metrics": {
            k: report["test"]["Chosen, calibrated"][k]
            for k in ("roc_auc", "brier", "accuracy", "f1", "calibration_error")
        },
        "check": sample,
        "files": files,
    }
    from service.model import Package

    (folder / "manifest.json").write_text(json.dumps(manifest, indent=1))
    loaded = Package(folder, checked=False)
    manifest["check"] = {"inputs": sample, "prediction": loaded.predict([sample])[0]}
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=1))
    (ROOT / "models" / "active").write_text(name + "\n")
    (ROOT / "reports" / f"{name}.json").write_text(json.dumps(report, indent=1))
    from training.report import write

    write(report)
    size = sum(f.stat().st_size for f in folder.iterdir()) / 1e6
    print(f"Saved {folder} ({size:.1f} MB)")


def example() -> list[float]:
    history = History()
    for i, right in enumerate((True, False, True, True)):
        history.add("a", right, 20.0, "mcq", 1000.0 + i)
    return history.inputs("a", 1, 90_000.0)


if __name__ == "__main__":
    main()
