"""Load a model package and predict. Refuses a file that is not the one that was tested."""

import hashlib
import json
import lzma
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from features import marks
from features.history import FEATURES, History
from service import learn

MEDIUM = 1
ENOUGH = 5  # answers on a topic. Below this the app says that there is not enough evidence.
RANGE = 1.28  # four out of five students are expected inside the range


class BadPackage(Exception):
    pass


def chance(margin: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-margin))


@dataclass
class Prediction:
    probability: float
    low: float
    high: float
    answers: int

    @property
    def enough(self) -> bool:
        return self.answers >= ENOUGH


class Package:
    def __init__(self, folder: Path, checked: bool = True) -> None:
        text = (folder / "manifest.json").read_bytes()
        self.manifest = json.loads(text)
        # It covers every model file, because the manifest holds their fingerprints.
        self.fingerprint = hashlib.sha256(text).hexdigest()
        wanted = self.manifest["features"]
        if not set(wanted) <= set(FEATURES):
            raise BadPackage("The model was trained with other inputs than this code makes")
        # A model may leave out an input that its training data did not have.
        self._columns = [FEATURES.index(f) for f in wanted]
        self._models = []
        for name, expected in sorted(self.manifest["files"].items()):
            data = (folder / Path(name).name).read_bytes()
            if hashlib.sha256(data).hexdigest() != expected:
                raise BadPackage(f"{name} is not the file that was tested")
            self._models.append(self._load(lzma.decompress(data)))
        check = self.manifest["check"]
        if checked and abs(self.predict([check["inputs"]])[0] - check["prediction"]) > 1e-5:
            raise BadPackage("The model does not give the prediction it gave after training")

    @property
    def name(self) -> str:
        return self.manifest["name"]

    def _load(self, data: bytes):  # type: ignore[no-untyped-def]
        if self.manifest["kind"] == "logistic":
            parts = json.loads(data)
            weights, shift = np.array(parts["weights"]), parts["shift"]
            return lambda rows: rows @ weights + shift
        import xgboost as xgb

        booster = xgb.Booster(params={"nthread": 1})
        booster.load_model(bytearray(data))
        return lambda rows: booster.inplace_predict(rows, predict_type="margin")

    def _margin(self, model, rows: np.ndarray) -> np.ndarray:  # type: ignore[no-untyped-def]
        c = self.manifest["calibration"]
        return c["slope"] * model(rows[:, self._columns]) + c["shift"]

    def margin(self, rows: np.ndarray) -> np.ndarray:
        """The prediction before it becomes a chance. Further learning starts from it."""
        return self._margin(self._models[0], rows)

    def predict(self, rows: list[list[float]]) -> list[float]:
        """The chance of a right answer for each row of inputs."""
        return chance(self.margin(np.array(rows, dtype=np.float32))).tolist()

    def mastery(
        self, history: History, topics: list, at: float, trees: str | None = None
    ) -> list[Prediction]:
        """The chance of answering a medium question on each topic right, with a range.

        The range joins two errors: how much the model depends on which students it saw, and how
        far real students were from their prediction with this many answers. `trees` is what was
        learned from this app's own students.
        """
        if not topics:
            return []
        rows = np.array([history.inputs(t, MEDIUM, at) for t in topics], dtype=np.float32)
        margins = [self._margin(m, rows) for m in self._models]
        if trees:
            margins = [learn.correct(trees, rows, m) for m in margins]
        main, *rest = (chance(m) for m in margins)
        others = np.stack(rest)
        found = []
        for i, topic in enumerate(topics):
            count = history.topics[topic].count if topic in history.topics else 0
            spread = next(
                s
                for low, s in sorted(
                    ((int(k), v) for k, v in self.manifest["spread"].items()), reverse=True
                )
                if count >= low
            )
            width = RANGE * float(np.hypot(others[:, i].std(), spread))
            p = float(main[i])
            found.append(Prediction(p, max(0.0, p - width), min(1.0, p + width), count))
        return found


class ExamPackage:
    """The model that predicts the mark of the final exam from the marks before it."""

    def __init__(self, folder: Path) -> None:
        import xgboost as xgb

        self.manifest = json.loads((folder / "manifest.json").read_bytes())
        if tuple(self.manifest["features"]) != marks.FEATURES:
            raise BadPackage("The exam model was trained with other inputs than this code makes")
        data = (folder / "model.json.xz").read_bytes()
        if hashlib.sha256(data).hexdigest() != self.manifest["file"]:
            raise BadPackage("The exam model is not the file that was tested")
        self._model = xgb.Booster(params={"nthread": 1})
        self._model.load_model(bytearray(lzma.decompress(data)))
        check = self.manifest["check"]
        if abs(self._lines(check["inputs"])[1] - check["prediction"]) > 1e-3:
            raise BadPackage("The exam model does not give the prediction it gave after training")

    def _lines(self, inputs: list[float]) -> list[float]:
        found = self._model.inplace_predict(np.array([inputs], dtype=np.float32))
        return [min(100.0, max(0.0, float(v))) for v in np.sort(found.ravel())]

    def predict(self, given: list[tuple[float, float]], done: float) -> tuple[float, float, float]:
        """The likely mark, and the range where four out of five students are expected."""
        low, mark, high = self._lines(marks.inputs(given, done))
        widen = self.manifest["widen"]
        return mark, max(0.0, low - widen), min(100.0, high + widen)
