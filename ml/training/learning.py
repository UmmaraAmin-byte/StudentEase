"""Test the training on the app's own students with real students.

    python -m training.learning

The app does not have enough students yet. So the 1,261 university students of DBE-KT22 play them:
some are the class that the model learns from, and 400 others, whom it never sees, are the test.
Only the numbers are kept. Nothing that is learned here is shipped.
"""

import json

import numpy as np
import pandas as pd

from features.history import FEATURES
from service import learn
from service.model import chance
from training.prepare import DATA
from training.train import ROOT, SEED

SIZES = (10, 30, 60, 120, 300)
CLASSES = 5  # different classes of each size, because one could be lucky
TESTED = 400


def main() -> None:
    from service.app import package

    data = pd.read_parquet(DATA / "dbe_inputs.parquet")
    order = np.random.default_rng(SEED).permutation(data.student.unique())
    place = data.student.map({s: i for i, s in enumerate(order)}).to_numpy()
    rows = data[list(FEATURES)].to_numpy(np.float32)
    everyone = learn.Table(rows, data.is_correct.to_numpy(float), place, package.margin(rows))
    test = everyone.take(place < TESTED)
    before = learn.score(test.right, chance(test.margin))
    print("before", before)
    steps = []
    for size in SIZES:
        runs = []
        for i in range(CLASSES if size < 300 else 2):
            start = TESTED + (i * size) % (len(order) - TESTED - size)
            some = (place >= start) & (place < start + size)
            result = learn.learn_from(everyone.take(some))
            after = chance(learn.correct(result["trees"], test.rows, test.margin))
            runs.append(
                {
                    "answers": int(some.sum()),
                    "used": result["better"],
                    "promised": result["gain"]["value"],
                    **learn.score(test.right, after),
                }
            )
        keys = ("answers", "roc_auc", "brier", "accuracy", "expected")
        step = {"students": size, "classes": len(runs), "used": sum(r["used"] for r in runs)}
        step |= {k: float(np.mean([r[k] for r in runs])) for k in keys}
        step["worst_brier"] = max(r["brier"] for r in runs)
        # What would really have been used: the tested model wherever the training was refused.
        step["used_brier"] = float(
            np.mean([r["brier"] if r["used"] else before["brier"] for r in runs])
        )
        steps.append(step)
        print(step)
    report = {
        "model": package.name,
        "tested_students": TESTED,
        "tested_answers": len(test.right),
        "before": before,
        "steps": steps,
    }
    (ROOT / "models" / "learning-test.json").write_text(json.dumps(report, indent=1) + "\n")
    (ROOT / "reports" / "learning.md").write_text(text(report))


def text(r: dict) -> str:
    b = r["before"]
    lines = "\n".join(
        f"| {s['students']} | {s['answers']:,.0f} | {s['used']} of {s['classes']} | {s['roc_auc']:.3f} | "
        f"{s['brier']:.4f} | {s['worst_brier']:.4f} | {100 * (s['expected'] - b['happened']):+.1f} |"
        for s in r["steps"]
    )
    return f"""# Learning from the app's own students

This file is written by `python -m training.learning`. Every number comes from that run.

The app trains `{r["model"]}` further on the answers of its students who allow it
([how](../service/learn.py)). It does not have enough students yet, so real university students of a
database course (DBE-KT22, see the [model report](mastery-v2.md)) play them here. Some are the class that
the model learns from. The test is always the same {r["tested_students"]} other students with
{r["tested_answers"]:,} answers, whom it never sees.

| Class | Answers | Passed the check | ROC-AUC | Brier score (lower is better) | Worst class | Too hopeful by, in points |
| --- | --- | --- | --- | --- | --- | --- |
| Before | | | {b["roc_auc"]:.3f} | {b["brier"]:.4f} | | {100 * (b["expected"] - b["happened"]):+.1f} |
{lines}

Rows are averages over the classes. "Passed the check" counts the trainings that the app would have
used: the error for unseen students must become smaller by more than chance.

## What this shows, and what not

- The tested model learned from school pupils and is too hopeful for these students. A class of 30
  is enough to correct most of that, and to order the students better.
- It is one course. The students of the app take many, so its gains can be smaller. That is why each
  training is checked on students it has not seen, and is not used if it does not help.
- Nothing that was learned here is part of the app.
"""


if __name__ == "__main__":
    main()
