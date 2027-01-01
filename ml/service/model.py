"""Load a model package and predict. Refuses a file that is not the one that was tested."""

import hashlib
import json
import lzma
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from features.history import FEATURES, History

MEDIUM = 1
ENOUGH = 5  # answers on a topic. Below this the app says that there is not enough evidence.
RANGE = 1.28  # four out of five students are expected inside the range


class BadPackage(Exception):
    pass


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

    def _probability(self, model, rows: np.ndarray) -> np.ndarray:  # type: ignore[no-untyped-def]
        c = self.manifest["calibration"]
        margin = model(rows[:, self._columns])
        return 1 / (1 + np.exp(-(c["slope"] * margin + c["shift"])))

    def predict(self, rows: list[list[float]]) -> list[float]:
        """The chance of a right answer for each row of inputs."""
        return self._probability(self._models[0], np.array(rows, dtype=np.float32)).tolist()

    def mastery(self, history: History, topics: list, at: float) -> list[Prediction]:
        """The chance of answering a medium question on each topic right, with a range.

        The range joins two errors: how much the model depends on which students it saw, and how
        far real students were from their prediction with this many answers.
        """
        if not topics:
            return []
        rows = np.array([history.inputs(t, MEDIUM, at) for t in topics], dtype=np.float32)
        main = self._probability(self._models[0], rows)
        others = np.stack([self._probability(m, rows) for m in self._models[1:]])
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
