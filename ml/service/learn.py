"""Let the model learn from answers of this app's own students.

The tested model stays as it is. A few small trees are trained on top of it, with its prediction
as their starting point, so a small class can correct it but cannot replace what it learned from
millions of answers. Every training starts from the tested model and uses only the answers that
are allowed now. What a student took back is therefore forgotten by the next training.

The result is used only if it is better for students it has not seen, by more than chance.
"""

import base64
import lzma
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import numpy as np
import xgboost as xgb

from features.history import DAY, FEATURES, LEVELS, History

MOST_ROUNDS = 100
OUTER, INNER = 5, 3
RESAMPLES = 1_000
SEED = 20260
# More success may never lower a prediction, and a harder question may never raise it.
DIRECTIONS = {
    "correct": 1,
    "incorrect": -1,
    "success_rate": 1,
    "recent_rate": 1,
    "overall_rate": 1,
    "level": -1,
}
SETTINGS = {
    "objective": "binary:logistic",
    "eval_metric": "logloss",
    "tree_method": "hist",
    "learning_rate": 0.1,
    "max_depth": 3,
    "min_child_weight": 10,
    "lambda": 5,
    "subsample": 0.8,
    "base_score": 0.5,
    "nthread": 2,
    "seed": SEED,
    "monotone_constraints": tuple(DIRECTIONS.get(f, 0) for f in FEATURES),
}


@dataclass
class Answered:
    topic: str
    right: bool
    level: str
    kind: str
    seconds: float | None
    days_before: int


@dataclass
class Table:
    rows: np.ndarray
    right: np.ndarray
    student: np.ndarray  # the place of the student in the list, for each row
    margin: np.ndarray  # what the tested model says

    def take(self, chosen: np.ndarray) -> "Table":
        return Table(*(part[chosen] for part in vars(self).values()))

    def matrix(self) -> xgb.DMatrix:
        return xgb.DMatrix(self.rows, self.right, base_margin=self.margin)


def table(students: Sequence[Sequence[Answered]], margin: Callable) -> Table:
    """Each row holds what was known just before the answer."""
    rows, right, owner = [], [], []
    for place, answers in enumerate(students):
        history, at = History(), 0.0
        for a in answers:
            at += a.days_before * DAY
            rows.append(history.inputs(a.topic, LEVELS.index(a.level), at))
            right.append(a.right)
            owner.append(place)
            history.add(a.topic, a.right, a.seconds, a.kind, at)
    inputs = np.array(rows, dtype=np.float32)
    return Table(inputs, np.array(right, dtype=float), np.array(owner), margin(inputs))


def _groups(students: int, count: int, seed: int) -> np.ndarray:
    return np.random.default_rng(seed).permutation(np.arange(students) % count)


def _train(data: Table, rounds: int, check: Table | None = None) -> tuple[xgb.Booster, dict]:
    seen: dict = {}
    sets = [(data.matrix(), "seen")] + ([(check.matrix(), "unseen")] if check else [])
    model = xgb.train(
        SETTINGS, sets[0][0], rounds, evals=sets, evals_result=seen, verbose_eval=False
    )
    return model, seen


def _curves(data: Table, parts: int, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """The error after each round, for the students in the training and for those left out."""
    people, where = np.unique(data.student, return_inverse=True)
    group = _groups(len(people), parts, seed)[where]
    seen, unseen, sizes = [], [], []
    for g in range(parts):
        _, errors = _train(data.take(group != g), MOST_ROUNDS, data.take(group == g))
        seen.append(errors["seen"]["logloss"])
        unseen.append(errors["unseen"]["logloss"])
        sizes.append((group == g).sum())
    return np.mean(seen, 0), np.average(unseen, axis=0, weights=sizes)


def _auc(right: np.ndarray, p: np.ndarray) -> float:
    values, place, count = np.unique(p, return_inverse=True, return_counts=True)
    rank = (np.cumsum(count) - (count - 1) / 2)[place]
    good = right.sum()
    bad = len(right) - good
    return (
        float((rank[right > 0].sum() - good * (good + 1) / 2) / (good * bad)) if good * bad else 0.5
    )


def score(right: np.ndarray, p: np.ndarray) -> dict[str, float]:
    return {
        "brier": float(np.mean((p - right) ** 2)),
        "roc_auc": _auc(right, p),
        "accuracy": float(np.mean((p >= 0.5) == (right > 0))),
        "expected": float(p.mean()),
        "happened": float(right.mean()),
    }


def _gain(data: Table, before: np.ndarray, after: np.ndarray) -> dict[str, float]:
    """How much smaller the error became, with a 95% range from drawing whole students again."""
    gaps = (before - data.right) ** 2 - (after - data.right) ** 2
    _, where = np.unique(data.student, return_inverse=True)
    sums, sizes = np.bincount(where, gaps), np.bincount(where)
    random = np.random.default_rng(SEED)
    draws = random.integers(0, len(sums), (RESAMPLES, len(sums)))
    low, high = np.quantile(sums[draws].sum(1) / sizes[draws].sum(1), [0.025, 0.975])
    return {"value": float(gaps.mean()), "low": float(low), "high": float(high)}


def learn(students: Sequence[Sequence[Answered]], margin: Callable) -> dict[str, Any]:
    return learn_from(table(students, margin))


def learn_from(data: Table) -> dict[str, Any]:
    """Train, compare on unseen students, and return the trees with everything that was measured."""
    people, where = np.unique(data.student, return_inverse=True)
    # Each fifth of the students is predicted by trees that never saw them. The number of rounds
    # is chosen without them too.
    group = _groups(len(people), OUTER, SEED)[where]
    after = np.empty(len(data.right))
    for g in range(OUTER):
        others, held = data.take(group != g), group == g
        rounds = int(np.argmin(_curves(others, INNER, SEED + g + 1)[1])) + 1
        model, _ = _train(others, rounds)
        after[held] = model.predict(data.take(held).matrix())
    before = 1 / (1 + np.exp(-data.margin))
    gain = _gain(data, before, after)

    seen, unseen = _curves(data, OUTER, SEED)
    rounds = int(np.argmin(unseen)) + 1
    model, _ = _train(data, rounds)
    weight = model.get_score(importance_type="total_gain")
    total = sum(weight.values()) or 1
    return {
        "students": len(people),
        "answers": len(data.right),
        "rounds": rounds,
        "before": score(data.right, before),
        "after": score(data.right, after),
        "gain": gain,
        "better": gain["low"] > 0,
        "curve": [
            {"round": i + 1, "seen": float(seen[i]), "unseen": float(unseen[i])}
            for i in range(0, MOST_ROUNDS, 2)
        ],
        "inputs": {FEATURES[int(k[1:])]: float(v) / total for k, v in weight.items()},
        "trees": pack(model),
    }


def pack(model: xgb.Booster) -> str:
    return base64.b64encode(lzma.compress(bytes(model.save_raw("json")))).decode()


@lru_cache(maxsize=4)
def unpack(trees: str) -> xgb.Booster:
    model = xgb.Booster(params={"nthread": 1})
    model.load_model(bytearray(lzma.decompress(base64.b64decode(trees))))
    return model


def correct(trees: str, rows: np.ndarray, margin: np.ndarray) -> np.ndarray:
    """What the tested model says, moved by what it learned from this app's students."""
    return unpack(trees).inplace_predict(rows, base_margin=margin, predict_type="margin")
