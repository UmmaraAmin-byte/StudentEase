"""The prediction service. It gets answers without any name or ID of the student, and keeps none."""

import json
import os
import time
from pathlib import Path
from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel, Field

from features.history import History
from features.marks import FEWEST_MARKS
from service import learn, practice
from service.model import ENOUGH, ExamPackage, Package

MODELS = Path(__file__).parents[1] / "models"


def active() -> Package:
    name = os.environ.get("MODEL_NAME") or (MODELS / "active").read_text().strip()
    return Package(MODELS / Path(name).name)


package = active()  # a damaged model stops the start, so it can never answer
exam_package = ExamPackage(MODELS / (MODELS / "active-exam").read_text().strip())
app = FastAPI(title="ExamReady predictions", docs_url=None, redoc_url=None)


class AnswerIn(BaseModel):
    topic: str = Field(max_length=64)
    right: bool
    seconds: float | None = Field(default=None, ge=0)
    kind: str = Field(max_length=32, description="The question format")
    at: float = Field(description="Unix time in seconds")


class MasteryIn(BaseModel):
    answers: list[AnswerIn] = Field(max_length=20_000)
    topics: list[str] = Field(max_length=500)
    at: float | None = None
    learned: str | None = Field(default=None, description="Trees from /learn, used on top")


class TopicMastery(BaseModel):
    topic: str
    probability: float
    low: float
    high: float
    answers: int
    enough: bool


class MasteryOut(BaseModel):
    model: str
    topics: list[TopicMastery]


class ModelOut(BaseModel):
    name: str
    kind: str
    created: str
    fingerprint: str
    metrics: dict[str, float]
    enough_answers: int


# These run in threads, so one long history does not hold up the others.
@app.post("/predict/mastery")
def predict_mastery(body: MasteryIn) -> MasteryOut:
    history = History()
    for a in sorted(body.answers, key=lambda a: a.at):
        history.add(a.topic, a.right, a.seconds, a.kind, a.at)
    found = package.mastery(history, body.topics, body.at or time.time(), body.learned)
    return MasteryOut(
        model=package.name,
        topics=[
            TopicMastery(
                topic=t,
                probability=p.probability,
                low=p.low,
                high=p.high,
                answers=p.answers,
                enough=p.enough,
            )
            for t, p in zip(body.topics, found, strict=True)
        ],
    )


@app.get("/model")
def model() -> ModelOut:
    m = package.manifest
    return ModelOut(
        name=m["name"],
        kind=m["kind"],
        created=m["created"],
        fingerprint=package.fingerprint,
        metrics=m["metrics"],
        enough_answers=ENOUGH,
    )


class TrainingAnswer(BaseModel):
    topic: str = Field(max_length=64)
    right: bool
    level: Literal["easy", "medium", "difficult"]
    kind: str = Field(max_length=32)
    seconds: float | None = Field(default=None, ge=0)
    days_before: int = Field(description="Days since the answer before it")


class LearnIn(BaseModel):
    students: list[list[TrainingAnswer]] = Field(min_length=10, max_length=20_000)


class PracticeIn(BaseModel):
    students: int = Field(ge=10, le=300)
    seed: int = Field(ge=0)


class Score(BaseModel):
    brier: float
    roc_auc: float
    accuracy: float
    expected: float = Field(description="The share of right answers that was predicted")
    happened: float


class Gain(BaseModel):
    value: float
    low: float
    high: float


class Round(BaseModel):
    round: int
    seen: float
    unseen: float


class LearnOut(BaseModel):
    students: int
    answers: int
    rounds: int
    before: Score
    after: Score
    gain: Gain
    better: bool
    curve: list[Round]
    inputs: dict[str, float]
    trees: str


@app.post("/learn")
def learn_from(body: LearnIn) -> LearnOut:
    """Nothing of it is kept here. The app stores the trees and sends them with each request."""
    students = [[learn.Answered(**a.model_dump()) for a in one] for one in body.students]
    return LearnOut(**learn.learn(students, package.margin))


@app.post("/learn/practice")
def learn_from_a_made_up_class(body: PracticeIn) -> LearnOut:
    """The same training on invented students, to show how it works."""
    return LearnOut(**learn.learn(practice.students(body.students, body.seed), package.margin))


@app.get("/learn/test")
def learning_test() -> dict:
    """How the training did on real university students. Written by training/learning.py."""
    return json.loads((MODELS / "learning-test.json").read_text())


class MarkIn(BaseModel):
    percent: float = Field(ge=0, le=100)
    weight: float = Field(ge=0)


class ExamIn(BaseModel):
    marks: list[MarkIn] = Field(min_length=FEWEST_MARKS, max_length=500)
    done: float = Field(ge=0, le=1, description="The share of the work before the exam with a mark")


class ExamOut(BaseModel):
    model: str
    mark: float
    low: float
    high: float
    mean_error: float


@app.post("/predict/exam")
def predict_exam(body: ExamIn) -> ExamOut:
    mark, low, high = exam_package.predict([(m.percent, m.weight) for m in body.marks], body.done)
    return ExamOut(
        model=exam_package.manifest["name"],
        mark=mark,
        low=low,
        high=high,
        mean_error=exam_package.manifest["metrics"]["mean_error"],
    )
