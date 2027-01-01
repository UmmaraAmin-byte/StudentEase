"""Turn the public answers into model inputs.

    python -m training.prepare

The model learns from XES3G5M (Liu et al., 2023), which is under the MIT licence, so it may be used
commercially. DBE-KT22 (Abdelrahman et al., 2022) only measures the finished model on university
students. Its terms are its own, so nothing is learned from it and the app ships none of it.
The files are downloaded to data/, which Git ignores.
"""

import argparse
import hashlib
import json
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

from features.history import FEATURES, History

DATA = Path(__file__).parents[1] / "data"
HUB = "https://huggingface.co/datasets/"
# Fixed revisions, so the same command always reads the same data.
XES = (
    HUB
    + "Atomi/XES3G5M_interaction_sequences/resolve/1954b417f2743af92be45218f79f61e4a4d4a78b/data/"
)
DBE = HUB + "Unggi/dbe-kt22_raw_data/resolve/be0a892587b7758f0741afa5f3863fe2790b36f3/"
SOURCES = {
    "xes3g5m_train.parquet": XES + "train-00000-of-00001.parquet",
    "xes3g5m.parquet": XES + "test-00000-of-00001.parquet",
    "dbe_transaction.csv": DBE + "Transaction.csv",
    "dbe_questions.csv": DBE + "Questions.csv",
    "dbe_topics.csv": DBE + "Question_KC_Relationships.csv",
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


def keep(answers: pd.DataFrame) -> pd.DataFrame:
    """In order of time, the first answer to each question, and not too many of one student."""
    answers = answers.sort_values(["student", "at"], kind="stable")
    # The app never asks a question twice. A repeated one would test memory of the answer.
    answers = answers.drop_duplicates(["student", "question"])
    return answers[answers.groupby("student").cumcount() < MOST_ANSWERS]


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


def save(name: str, answers: pd.DataFrame) -> None:
    table = pd.DataFrame(build_inputs(answers), columns=list(FEATURES))
    for column in ("student", "group", "is_correct", "at", "topic"):
        table[column] = answers[column].to_numpy()
    table.to_parquet(DATA / f"{name}_inputs.parquet")
    print(name, len(table), "answers,", table.student.nunique(), "students")


def prepare_xes(students: int) -> None:
    names = ["questions", "concepts", "responses", "timestamps", "selectmasks", "is_repeat"]
    files = ("xes3g5m_train.parquet", "xes3g5m.parquet")
    raw = pd.concat([pd.read_parquet(DATA / f, columns=["uid", *names]) for f in files])
    some = np.random.default_rng(1).permutation(np.sort(raw.uid.unique()))[:students]
    raw = raw[raw.uid.isin(some)]
    long = raw.explode(names, ignore_index=True)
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
    answers["group"] = answers.student.map({s: group_of(s) for s in answers.student.unique()})
    answers = keep(answers)
    levels = find_levels(answers, "question")
    save("xes", answers.assign(level=answers.question.map(levels).fillna(1).astype(int)))


def prepare_dbe() -> None:
    """A university database course. Its teachers set the levels, as the question writer does in
    the app. Nothing here is used for training."""
    raw = pd.read_csv(DATA / "dbe_transaction.csv")
    raw = raw[~raw.is_hidden]
    links = pd.read_csv(DATA / "dbe_topics.csv")
    # A question with several topics gets the rarest one, which says the most about it.
    links["size"] = links.groupby("knowledgecomponent_id").question_id.transform("size")
    links = links.sort_values(["size", "knowledgecomponent_id"]).drop_duplicates("question_id")
    topics = links.set_index("question_id").knowledgecomponent_id
    levels = pd.read_csv(DATA / "dbe_questions.csv").set_index("id").difficulty - 1
    begin, end = (
        pd.to_datetime(raw[c], format="ISO8601", utc=True) for c in ("start_time", "end_time")
    )
    answers = pd.DataFrame(
        {
            "student": "d" + raw.student_id.astype(str),
            "question": raw.question_id,
            "topic": raw.question_id.map(topics),
            "level": raw.question_id.map(levels),
            "is_correct": raw.answer_state.astype(bool),
            "at": (end - pd.Timestamp(0, tz="UTC")).dt.total_seconds(),
            "seconds": (end - begin).dt.total_seconds(),
            "kind": 0,
            "group": "test",
        }
    ).dropna(subset=["topic", "level"])
    save("dbe", keep(answers))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--students", type=int, default=9_000, help="There are 18,066")
    students = parser.parse_args().students
    fetch()
    prepare_xes(students)
    prepare_dbe()
    digests = {n: hashlib.sha256((DATA / n).read_bytes()).hexdigest() for n in SOURCES}
    settings = {"students": students, "most_answers": MOST_ANSWERS, "sources": digests}
    (DATA / "prepared.json").write_text(json.dumps(settings, indent=1))


if __name__ == "__main__":
    main()
