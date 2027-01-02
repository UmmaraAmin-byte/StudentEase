"""The prepared courses in `content`, and the PDF files made from them."""

import re
import tomllib
from functools import lru_cache
from pathlib import Path
from typing import Any

from fpdf import FPDF
from pydantic import BaseModel

CONTENT = Path(__file__).parent / "content"


class Section(BaseModel):
    title: str
    text: str

    @property
    def sentences(self) -> list[str]:
        return re.split(r"(?<=[.!?])\s+", self.text)


class Question(BaseModel):
    topic: str
    type: str
    level: str
    body: str
    options: list[tuple[str, str]] = []  # the right one first, each with its misconception
    key: str = ""
    wrong: str = ""
    points: list[str] = []
    explanation: str
    quote: str
    # Only for written answers: what the demo student wrote, and how it was marked.
    given: str = ""
    marks: list[str] = []
    feedback: str = ""
    confidence: str = "high"
    misconception: tuple[str, str] | None = None
    reserved: bool = False  # kept for the tests that wait for the person who shows the app


class Topic(BaseModel):
    name: str
    weight: float
    after: str | None = None
    why: str = ""
    skill: tuple[float, float]  # the share of right answers at the start and at the end
    advice: str
    sections: list[Section]
    questions: list[Question]

    def quote(self, place: str) -> str:
        """ "2.3" is the third sentence of the second section."""
        section, sentence = map(int, place.split("."))
        return self.sections[section - 1].sentences[sentence - 1]


class Conflict(BaseModel):
    topic: str
    quote: str
    other: str
    explanation: str


class Extra(BaseModel):
    name: str
    title: str
    sections: list[Section]


class Turn(BaseModel):
    ask: str
    answer: list[tuple[str, str]] = []  # a paragraph and the sentence it rests on
    general: str | None = None


class Chat(BaseModel):
    day: int
    depth: str
    turns: list[Turn]


class AssignmentPart(BaseModel):
    heading: str
    question: str = ""
    marks: float | None = None
    pieces: list[tuple[str, str]]  # the text and the sentence it rests on, or nothing
    add: list[str] = []
    viva: list[tuple[str, str]] = []
    edited: str = ""  # what the demo student made of it


class Assignment(BaseModel):
    title: str
    number: str
    teacher: str
    due_in: int
    sheet: str
    parts: list[AssignmentPart]


class Course(BaseModel):
    title: str
    code: str
    exam_in: int
    exam_format: str
    target: float
    uploaded: int  # days, counted from today
    mapped: int
    diagnostic: int
    quizzes: list[tuple[int, int]]  # day and number of questions
    mock: tuple[int, int] | None = None  # day and minutes
    ready_quiz: int
    ready_mock: int | None = None  # minutes
    ready_paper: str | None = None
    credits: tuple[int, int]  # theory and lab
    aim: str  # the grade that the student wants
    graded: dict[str, list[float]]  # the marks so far, for each part of the marking scheme
    topics: list[Topic]
    extra: list[Extra] = []
    conflict: Conflict | None = None
    chats: list[Chat] = []
    assignments: list[Assignment] = []

    def topic(self, name: str) -> Topic:
        return next(t for t in self.topics if t.name == name)


def _question(topic: str, row: list[Any], quotes: Topic, reserved: bool) -> Question:
    kind, level, body, *rest = row
    given: dict[str, Any] = {}
    if kind == "mcq":
        right, *others, explanation, quote = rest
        pairs = [(o.split(" | ", 1)[0], o.split(" | ", 1)[1]) for o in others]
        given = {"options": [(right, ""), *pairs], "key": right}
    elif kind == "tf":
        key, explanation, quote = rest
        given = {"key": key}
    elif kind == "blank":
        key, wrong, explanation, quote = rest
        given = {"key": key, "wrong": wrong}
    else:
        points, explanation, quote, answer, marks, feedback, confidence, *more = rest
        given = {
            "points": points.split("|"),
            "given": answer,
            "marks": marks.split("|"),
            "feedback": feedback,
            "confidence": confidence,
            "misconception": tuple(more[0].split(" | ", 1)) if more else None,
        }
    return Question(
        topic=topic,
        type={"tf": "true_false"}.get(kind, kind),
        level=level,
        body=body,
        explanation=explanation,
        quote=quotes.quote(quote),
        reserved=reserved,
        **given,
    )


def _sections(rows: list[list[str]]) -> list[dict[str, str]]:
    return [{"title": title, "text": text} for title, text in rows]


# The courses of the sample students say nothing about one student's month.
_NO_STORY: dict[str, Any] = {
    "exam_in": 20,
    "exam_format": "mixed",
    "target": 75,
    "uploaded": 0,
    "mapped": 0,
    "diagnostic": 0,
    "quizzes": [],
    "ready_quiz": 0,
    "credits": [3, 1],
    "aim": "B",
    "graded": {},
}


@lru_cache
def courses() -> list[Course]:
    """Those of the demo student."""
    return _read(CONTENT)


@lru_cache
def class_courses() -> list[Course]:
    """Those of the sample students: the ones above and more."""
    return [*courses(), *_read(CONTENT / "class")]


def _read(folder: Path) -> list[Course]:
    found = []
    for file in sorted(folder.glob("*.toml")):
        data = _NO_STORY | tomllib.loads(file.read_text("utf-8"))
        for row in data["topics"]:
            row["sections"] = _sections(row["sections"])
            waiting = [(q, False) for q in row.pop("questions")]
            waiting += [(q, True) for q in row.pop("reserved", [])]
            topic = Topic(**row, questions=[])
            row["questions"] = [_question(topic.name, q, topic, r) for q, r in waiting]
        by_name = {row["name"]: Topic(**row) for row in data["topics"]}
        for row in data.get("extra", []):
            row["sections"] = _sections(row["sections"])
        if "conflict" in data:
            data["conflict"]["quote"] = by_name[data["conflict"]["topic"]].quote(
                data["conflict"]["quote"]
            )
        for chat in data.get("chats", []):
            for turn in chat["turns"]:
                turn["answer"] = [
                    (text, by_name[topic].quote(place))
                    for text, topic, place in turn.get("answer", [])
                ]
        for part in (p for a in data.get("assignments", []) for p in a["parts"]):
            part["pieces"] = [
                (text, by_name[topic].quote(place) if topic else "")
                for text, topic, place in part["pieces"]
            ]
        found.append(Course(**data))
    return found


# --- Files -----------------------------------------------------------------------------


def _pdf(title: str, sections: list[Section]) -> bytes:
    """One page for each section, with the title at the top, as on slides."""
    pdf = FPDF("L", format="A5")
    pdf.set_margin(16)

    def write(size: int, text: str, style: str = "", space: float = 3) -> None:
        pdf.set_font("Helvetica", style, size)
        pdf.multi_cell(0, size * 0.55, text, new_x="LMARGIN", new_y="NEXT", align="L")
        pdf.ln(space)

    for section in sections:
        pdf.add_page()
        write(18, title, "B")
        write(14, section.title, "B")
        write(12, section.text)
    return bytes(pdf.output())


def files(course: Course) -> list[tuple[str, bytes]]:
    outline = " ".join(f"{t.name}: {t.weight:g} percent of the exam." for t in course.topics)
    found = [
        (
            "Course outline.pdf",
            _pdf(
                f"{course.title} ({course.code})",
                [
                    Section(title="Topics of the final exam", text=outline),
                    Section(
                        title="How the course is graded",
                        text="Quizzes and assignments count 25 percent, the midterm exam 25 "
                        "percent and the final exam 50 percent.",
                    ),
                ],
            ),
        )
    ]
    taught = [t for t in course.topics if t.sections]
    found += [
        (f"Lecture {n:02} {t.name}.pdf", _pdf(t.name, t.sections)) for n, t in enumerate(taught, 1)
    ]
    written = [q for t in taught for q in t.questions if q.points and not q.reserved]
    if written:
        text = [Section(title=f"Question {n}", text=q.body) for n, q in enumerate(written, 1)]
        found.append(("Past paper 2025.pdf", _pdf(f"{course.title}, past paper 2025", text)))
    found += [(e.name, _pdf(e.title, e.sections)) for e in course.extra]
    return found
