"""Turn the EdNet and XES3G5M files into model inputs.

    python -m training.prepare --students 20000

EdNet (Choi et al., 2020) is under CC BY-NC 4.0 and XES3G5M (Liu et al., 2023) is under MIT.
The files are downloaded to data/, which Git ignores.
"""

import argparse
import hashlib
import json
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from features.history import FEATURES, History

DATA = Path(__file__).parents[1] / "data"
HUB = "https://huggingface.co/datasets/"
SOURCES = {
    # Fixed revisions, so the same command always reads the same data.
    "ednet_answers.parquet": HUB
    + "mgor/EDNet/resolve/2e0fb7f2f0dbcb8cd62a29bb30d9e89ec943a145/kt1/train-00000-of-00011.parquet",
    "ednet_questions.parquet": HUB
    + "mgor/EDNet/resolve/2e0fb7f2f0dbcb8cd62a29bb30d9e89ec943a145/questions/train-00000-of-00001.parquet",
    "xes3g5m.parquet": HUB
    + "Atomi/XES3G5M_interaction_sequences/resolve/1954b417f2743af92be45218f79f61e4a4d4a78b/data/test-00000-of-00001.parquet",
}
MOST_ANSWERS = 300  # per student, so that a few very active ones do not decide everything
FEWEST_FOR_LEVEL = 20
SPLIT = (("train", 70), ("validation", 80), ("test", 100))


def fetch() -> None:
    DATA.mkdir(exist_ok=True)
    for name, url in SOURCES.items():
        if not (DATA / name).exists():
            part = DATA / f"{name}.part"
            urllib.request.urlretrieve(url, part)  # noqa: S310 - fixed https addresses
            part.rename(DATA / name)


def group_of(student: str) -> str:
    """Always the same group for the same student, whatever else is in the data."""
    place = int(hashlib.sha256(f"examready-1:{student}".encode()).hexdigest(), 16) % 100
    return next(name for name, below in SPLIT if place < below)


def read_ednet(students: int) -> pd.DataFrame:
    file = pq.ParquetFile(DATA / "ednet_answers.parquet")
    columns = ["timestamp", "question_id", "elapsed_time", "subject_id", "is_correct"]
    parts, seen = [], set()
    for batch in file.iter_batches(batch_size=500_000, columns=columns):
        part = batch.to_pandas()
        parts.append(part)
        seen |= set(part.subject_id.unique())
        if len(seen) > students:
            break
    answers = pd.concat(parts, ignore_index=True)
    # The last student can be cut off by the end of the batch.
    keep = answers.subject_id.drop_duplicates().iloc[:students]
    return answers[answers.subject_id.isin(keep)]


def clean(answers: pd.DataFrame, questions: pd.DataFrame) -> pd.DataFrame:
    answers = answers.merge(questions[["question_id", "part", "tags"]], on="question_id")
    answers = answers[answers.tags.astype(str) != "-1"].copy()
    answers["group"] = answers.subject_id.map({s: group_of(s) for s in answers.subject_id.unique()})
    answers = answers.sort_values(["subject_id", "timestamp"], kind="stable")
    # The app never asks a question twice. A repeated one would test memory of the answer.
    answers = answers.drop_duplicates(["subject_id", "question_id"])
    return answers[answers.groupby("subject_id").cumcount() < MOST_ANSWERS]


def add_topics(answers: pd.DataFrame) -> pd.Series:
    """A question has several tags. Its topic is the rarest one, which says the most about it."""
    training = answers[answers.group == "train"]
    counts = training.tags.str.split(";").explode().value_counts()
    rarest = {
        tags: min(tags.split(";"), key=lambda t: (counts.get(t, 0), t))
        for tags in answers.tags.unique()
    }
    return answers.tags.map(rarest)


def find_levels(answers: pd.DataFrame, question: str) -> dict:
    """Easy, medium or difficult by the share of wrong answers, in three equal groups.

    Only training students are counted, or the answer to predict would leak into the level.
    """
    training = answers[answers.group == "train"]
    stats = training.groupby(question).is_correct.agg(["sum", "count"])
    stats = stats[stats["count"] >= FEWEST_FOR_LEVEL]
    share = (stats["sum"] + 1) / (stats["count"] + 2)
    easy, difficult = share.quantile([2 / 3, 1 / 3])
    return {q: 0 if s > easy else 2 if s <= difficult else 1 for q, s in share.items()}


def build_inputs(answers: pd.DataFrame) -> np.ndarray:
    """Answers must be sorted by student and time. Questions shown together share one time, and
    none of them may see the result of another."""
    rows = np.empty((len(answers), len(FEATURES)), dtype=np.float32)
    student = when = None
    history = History()
    waiting: list[tuple] = []
    columns = ["student", "topic", "level", "is_correct", "seconds", "kind", "at"]
    for i, (who, topic, level, right, seconds, kind, at) in enumerate(
        answers[columns].itertuples(index=False, name=None)
    ):
        if who != student:
            student, history, waiting = who, History(), []
        elif at != when:
            for one in waiting:
                history.add(*one)
            waiting = []
        when = at
        rows[i] = history.inputs(topic, level, at)
        waiting.append((topic, bool(right), seconds, kind, at))
    return rows


def save(name: str, answers: pd.DataFrame, levels: dict, question: str) -> None:
    answers = answers.assign(level=answers[question].map(levels).fillna(1).astype(int))
    inputs = build_inputs(answers)
    table = pd.DataFrame(inputs, columns=list(FEATURES))
    for column in ("student", "group", "is_correct", "at", "topic"):
        table[column] = answers[column].to_numpy()
    table.to_parquet(DATA / f"{name}_inputs.parquet")
    print(name, len(table), "answers,", table.student.nunique(), "students")


def prepare_ednet(students: int) -> None:
    questions = pd.read_parquet(DATA / "ednet_questions.parquet")
    answers = clean(read_ednet(students), questions)
    answers["topic"] = add_topics(answers)
    answers["student"] = answers.subject_id
    answers["seconds"] = answers.elapsed_time / 1000
    answers["at"] = answers.timestamp / 1000
    answers["kind"] = answers.part
    save("ednet", answers, find_levels(answers, "question_id"), "question_id")


def prepare_xes() -> None:
    """Another country, age and subject, and no response times. Used only for testing.

    The levels come from other students of this data set: half of them set the levels, and the
    other half are tested.
    """
    raw = pd.read_parquet(DATA / "xes3g5m.parquet")
    names = ["questions", "concepts", "responses", "timestamps", "selectmasks", "is_repeat"]
    long = raw[["uid", *names]].explode(names, ignore_index=True)
    # A question with several concepts is repeated once for each. Only the first row counts.
    long = long[(long.selectmasks == 1) & (long.is_repeat == 0) & (long.responses >= 0)]
    answers = pd.DataFrame(
        {
            "student": "x" + long.uid.astype(str),
            "question": long.questions.astype(int),
            "topic": long.concepts.astype(int),
            "is_correct": long.responses.astype(bool),
            "at": long.timestamps.astype(float) / 1000,
            "seconds": None,
            "kind": 0,
        }
    )
    answers["group"] = [
        "train" if int(hashlib.sha256(s.encode()).hexdigest(), 16) % 2 else "test"
        for s in answers.student
    ]
    answers = answers.sort_values(["student", "at"], kind="stable")
    answers = answers.drop_duplicates(["student", "question"])
    answers = answers[answers.groupby("student").cumcount() < MOST_ANSWERS]
    levels = find_levels(answers, "question")
    save("xes", answers[answers.group == "test"], levels, "question")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--students", type=int, default=20_000)
    students = parser.parse_args().students
    fetch()
    prepare_ednet(students)
    prepare_xes()
    digests = {n: hashlib.sha256((DATA / n).read_bytes()).hexdigest() for n in SOURCES}
    settings = {"students": students, "most_answers": MOST_ANSWERS, "sources": digests}
    (DATA / "prepared.json").write_text(json.dumps(settings, indent=1))


if __name__ == "__main__":
    main()
