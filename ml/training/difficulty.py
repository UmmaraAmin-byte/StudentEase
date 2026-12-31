"""Compare ways to classify how difficult a question is from its words alone.

    python -m training.difficulty                    public exam questions
    python -m training.difficulty --labels mine.csv  your own questions, once you labelled them

The public questions are English reading exams for middle school, high school and college. Their
level is the exam they come from. The app does not use this classifier: it has to prove itself on
questions of real courses first. Until then a question keeps the level it was written for.
"""

import argparse
import json
import re
import urllib.request

import numpy as np
import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, f1_score
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import FeatureUnion, make_pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler
from sklearn.svm import LinearSVC

from training.prepare import DATA, HUB
from training.report import REPORTS

SEED = 20260
RACE = HUB + "ehovy/race/resolve/2fec9fd81f1dc971569a9b729c43f2f0e6436637/"
RACE_C = HUB + "tasksource/race-c/resolve/99b95125875f1ef0e47f89801cb435d14911fffa/"
FILES = {
    f"race-{level}-{part}.parquet": f"{RACE}{level}/{part}-00000-of-00001.parquet"
    for level in ("middle", "high")
    for part in ("train", "test")
} | {f"race-college-{part}.jsonl": f"{RACE_C}{part}.jsonl" for part in ("train", "test")}
LEVELS = ["middle", "high", "college"]
TRAIN_EACH, TEST_EACH = 6000, 700
LABELS = {"question", "options", "level"}


def fetch() -> None:
    DATA.mkdir(exist_ok=True)
    for name, url in FILES.items():
        if not (DATA / name).exists():
            part = DATA / f"{name}.part"
            urllib.request.urlretrieve(url, part)  # noqa: S310 - fixed https addresses
            part.rename(DATA / name)


def plain(text: str) -> str:
    """The files space their marks and gaps differently, which would give the source away."""
    text = re.sub(r"[_\s]*_[_\s]*", " gap ", str(text).lower())
    return " ".join(re.findall(r"[a-z]+|\d+", text))


def read_race(part: str, each: int) -> pd.DataFrame:
    found = []
    for level in LEVELS:
        if level == "college":
            rows = pd.read_json(DATA / f"race-college-{part}.jsonl", lines=True)
            rows = rows.rename(columns={"option": "options"})
        else:
            rows = pd.read_parquet(DATA / f"race-{level}-{part}.parquet")
        rows["text"] = [
            plain(f"{q} {' '.join(o)}") for q, o in zip(rows.question, rows.options, strict=True)
        ]
        rows["passage"] = [plain(a)[:300] for a in rows.article]
        rows["level"] = level
        found.append(rows[["text", "passage", "level"]].sample(each, random_state=SEED))
    return pd.concat(found, ignore_index=True)


def shape(texts: pd.Series) -> np.ndarray:
    """Length of the question and of its words, and how varied they are."""
    words = [t.split() or [""] for t in texts]
    return np.array(
        [
            [len(w), np.mean([len(x) for x in w]), len(set(w)) / len(w), sum(len(x) > 7 for x in w)]
            for w in words
        ]
    )


def options() -> dict[str, object]:
    def words() -> TfidfVectorizer:
        return TfidfVectorizer(ngram_range=(1, 2), min_df=3, sublinear_tf=True)

    both = FeatureUnion(
        [("words", words()), ("shape", make_pipeline(FunctionTransformer(shape), StandardScaler()))]
    )
    return {
        "Most common level": DummyClassifier(),
        "Length and word shape": make_pipeline(
            FunctionTransformer(shape), StandardScaler(), LogisticRegression()
        ),
        "Words, logistic regression": make_pipeline(words(), LogisticRegression(max_iter=500)),
        "Words, linear SVM": make_pipeline(words(), LinearSVC(C=0.1)),
        "Words and shape, logistic regression": make_pipeline(
            both, LogisticRegression(max_iter=1000)
        ),
    }


def spread(right: np.ndarray, groups: pd.Series) -> list[float]:
    """95% range of the accuracy, from resampling whole passages."""
    codes, names = pd.factorize(groups)
    random = np.random.default_rng(SEED)
    hits, sizes = np.bincount(codes, right), np.bincount(codes)
    found = []
    for _ in range(500):
        times = np.bincount(random.integers(0, len(names), len(names)), minlength=len(names))
        found.append((hits * times).sum() / (sizes * times).sum())
    return [float(q) for q in np.quantile(found, [0.025, 0.975])]


def compare(train: pd.DataFrame, test: pd.DataFrame, levels: list[str]) -> dict[str, dict]:
    if set(train.passage) & set(test.passage):
        raise SystemExit("A passage is in both groups")
    results = {}
    for name, model in options().items():
        guess = model.fit(train.text, train.level).predict(test.text)  # type: ignore[attr-defined]
        right = (guess == test.level).to_numpy()
        results[name] = {
            "accuracy": float(right.mean()),
            "range": spread(right, test.passage),
            "macro_f1": float(f1_score(test.level, guess, average="macro", zero_division=0)),
            "confusion": confusion_matrix(test.level, guess, labels=levels).tolist(),
        }
        print(f"{name:40} {results[name]['accuracy']:.3f}")
    return results


def table(results: dict[str, dict]) -> str:
    return "\n".join(
        f"| {n} | {r['accuracy']:.3f} ({r['range'][0]:.3f} to {r['range'][1]:.3f}) | "
        f"{r['macro_f1']:.3f} |"
        for n, r in results.items()
    )


HEAD = "| Method | Accuracy (95% range) | Macro F1 |\n| --- | --- | --- |\n"


def public() -> None:
    fetch()
    train, test = read_race("train", TRAIN_EACH), read_race("test", TEST_EACH)
    train = train[~train.passage.isin(test.passage)]
    results = compare(train, test, LEVELS)
    clean = [d[d.level != "college"] for d in (train, test)]
    same_source = compare(*clean, LEVELS[:2])
    best = max(results, key=lambda n: results[n]["accuracy"])
    rows = "\n".join(
        f"| {level} | " + " | ".join(map(str, row)) + " |"
        for level, row in zip(LEVELS, results[best]["confusion"], strict=True)
    )
    text = f"""# Question difficulty: comparison of classifiers

This file is written by `python -m training.difficulty`. Every number comes from that run.

The task: read a question with its options, without the passage it is about, and name the exam it
comes from: middle school, high school or college. Data: RACE (Lai et al., 2017) and RACE-C (Liang
et al., 2019), for non-commercial research. {len(train):,} questions train, {len(test):,} test, the same number for each
level. No passage is in both groups. Marks and spaces are removed, because the two sources write them
differently.

{HEAD}{table(results)}

Rows are the real level and columns the predicted one, for “{best}”:

| | {" | ".join(LEVELS)} |
| --- | --- | --- | --- |
{rows}

College questions come from another source than the other two, so a part of the result can be the
source and not the difficulty. Middle against high school, from one source:

{HEAD}{table(same_source)}

## What this does and does not show

The words of a question say something about its level: every method beats the most common level. The
level here is the school grade of an English reading exam. It is not the difficulty of a question
within one university course. So the app does not use this classifier. A question keeps the level that
it was written for, and the adaptive quiz follows real answers.

To test it on real course questions, label about 600 of them yourself in a file with the columns
`question`, `options` and `level`, see `training/labels-example.csv`. Then run
`python -m training.difficulty --labels your-file.csv`. Use it only if it clearly beats the most common
level there.
"""
    (REPORTS / "difficulty.md").write_text(text)
    saved = {"three_levels": results, "same_source": same_source, "seed": SEED}
    (REPORTS / "difficulty.json").write_text(json.dumps(saved, indent=1))


def own(path: str) -> None:
    rows = pd.read_csv(path, keep_default_na=False)
    if missing := LABELS - set(rows):
        raise SystemExit(f"These columns are missing: {', '.join(sorted(missing))}")
    wrong = set(rows.level) - {"easy", "medium", "difficult"}
    if wrong:
        raise SystemExit(f"The level must be easy, medium or difficult, not {wrong}")
    if len(rows) < 100:
        raise SystemExit("Label at least 100 questions. About 600 give a useful answer.")
    rows["text"] = [plain(f"{q} {o}") for q, o in zip(rows.question, rows.options, strict=True)]
    rows["passage"] = rows.text  # the same question twice stays in one group
    train, test = next(
        GroupShuffleSplit(1, test_size=0.3, random_state=SEED).split(rows, groups=rows.passage)
    )
    compare(rows.iloc[train], rows.iloc[test], ["easy", "medium", "difficult"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--labels", help="A CSV file with question, options and level")
    labels = parser.parse_args().labels
    own(labels) if labels else public()
