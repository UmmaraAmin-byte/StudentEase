"""The prediction service. It gets answers without any name or ID of the student, and keeps none."""

import os
import time
from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel, Field

from features.history import History
from service.model import ENOUGH, Package

MODELS = Path(__file__).parents[1] / "models"


def active() -> Package:
    name = os.environ.get("MODEL_NAME") or (MODELS / "active").read_text().strip()
    return Package(MODELS / Path(name).name)


package = active()  # a damaged model stops the start, so it can never answer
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
    found = package.mastery(history, body.topics, body.at or time.time())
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
