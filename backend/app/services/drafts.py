"""First drafts of an assignment, written by the LLM and checked by this code.

A paragraph gets a source number only if its quote really stands in the student's documents. What
comes from general knowledge has no number, and what only the student can know is left open with
"[Add: ...]". So the student always sees what to check and what to do.
"""

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Assignment, AssignmentPart, AssignmentSource, AssignmentTemplate, Course
from app.db.session import act_as
from app.platform import llm
from app.services import documents
from app.services.assignment_file import QUESTIONS
from app.services.documents import Hit
from app.services.passages import Passage, key, number, plain, show

MOST_PARTS = 15
AT_ONCE = 3  # parts in one request. More would make each answer shorter.
PASSAGES = 6  # for each part
# "[3]" is a source, but not in "marks[3]", which is code or mathematics.
MARK = re.compile(r"(?<![\w\])])\[(\d{1,3})\]")
CODE = re.compile(r"(```.*?(?:```|\Z)|`[^`\n]+`)", re.S)
_STATEMENT = (
    r"(?:CREATE (?:TABLE|DATABASE|VIEW|INDEX|UNIQUE)|INSERT INTO|SELECT|UPDATE|DELETE FROM"
    r"|ALTER TABLE|DROP (?:TABLE|DATABASE|VIEW|INDEX)"
    r"|USE|SHOW|DESCRIBE|START TRANSACTION|COMMIT|ROLLBACK)\b"
)
OPEN = re.compile(r"\[Add: [^\]]+\]")


class PartFound(BaseModel):
    label: str = Field(description='Its name in the text, such as "Question 2". Empty if none')
    question: str = Field(description="The complete wording, copied exactly, with all sub-parts")
    marks: float | None


class BriefFound(BaseModel):
    title: str = Field(
        description="Its topic, in at most 8 words, without the course and the assignment number"
    )
    parts: list[PartFound]


class CitationFound(BaseModel):
    passage: int
    quote: str = Field(description="Exact words of the passage that support the piece")


class PieceWritten(BaseModel):
    text: str = Field(description="One paragraph, one list, one table or one block of code")
    citations: list[CitationFound]


class VivaWritten(BaseModel):
    question: str
    answer: str


class PartWritten(BaseModel):
    part: int
    pieces: list[PieceWritten]
    add_yourself: list[str]
    viva: list[VivaWritten]


class DraftWritten(BaseModel):
    parts: list[PartWritten]


class AgainWritten(BaseModel):
    pieces: list[PieceWritten]
    add_yourself: list[str]


_SPLIT = f"""Split a teacher's assignment sheet into the parts that a student must answer.
Copy the wording of each part exactly and completely, with its sub-questions, data, tables and code.
Keep sub-questions such as (a) and (b) together with their main question.
Leave out names, dates, the grading scheme and general instructions, such as how to hand it in.
If the sheet sets one task without numbers, return it as one part.
Return at most {MOST_PARTS} parts, in the order of the sheet."""

_HOW = """Use the passages of the student's own course documents first, with their terms.
A piece that rests on a passage cites it, with a quote copied exactly.
What the passages do not cover, write from general knowledge with no citations. Keep it in pieces of
its own. Never invent a source, a measurement, a result or a personal experience.
Show every step of a calculation. Write complete programs, with short comments.
Put in "add_yourself" only what the student alone can provide, such as a screenshot of the program's
output, own measurements or an own opinion, each as a short instruction. Leave it empty otherwise.
Write clear, simple English, as a student of the course would. Say only what answers the question.
A piece is plain text. A list has one item per line, each starting with "- " or "1. ". A table is
written in Markdown with "|". Code, also a single statement, stands
between two lines of ```, with each statement on a line of its own. Write no headings, no bold text
and no source numbers."""

_SAME = """Answers that are finished stand in <finished>. Do not repeat them, but stay consistent
with them. A question that builds on another one uses exactly its tables, names and results."""

_DRAFT = f"""Write a first draft of the answer to each part of a student's assignment.
{_HOW}
The length follows the marks: about 50 to 80 words for each mark, or 120 to 300 without marks.
A part without a question is a section, such as an introduction or a conclusion. Write 60 to 120
words for it that fit this assignment, and name only what the sheet and the answers contain.
{_SAME}
Give two questions in "viva" that the teacher could ask to see whether the student understands the
answer, each with a short answer. Give none for a section.
Return every part with its id."""

_AGAIN = f"""Write a student's answer to a question of an assignment again, as the student wishes.
{_HOW}
{_SAME}
Keep what is right in the present answer, and keep the student's own facts and examples.
Keep every "[Add: ...]" that is still open, in "add_yourself"."""


# --- The questions ---------------------------------------------------------------------------


def split(user_id: uuid.UUID, brief: str) -> tuple[str, list[AssignmentPart]]:
    """The parts of the sheet. Wording that is not in the sheet is never kept as a question."""
    reply = llm.ask(user_id, _SPLIT, f"<sheet>\n{plain(brief)}\n</sheet>", BriefFound)
    words = f" {key(plain(brief))} "
    parts: list[AssignmentPart] = []
    for found in reply.parts[:MOST_PARTS]:
        question = found.question.strip()
        if not question or not _stands_in(question, words):
            continue
        label = " ".join(found.label.split()).strip(" .:")[:60]
        heading = label if label and f" {key(label)} " in words else f"Question {len(parts) + 1}"
        if label:  # it is the heading already
            question = re.sub(rf"^{re.escape(label)}[\s.:)-]+(?=\S)", "", question, flags=re.I)
        marks = found.marks if found.marks and 0 < found.marks <= 1000 else None
        parts.append(AssignmentPart(heading=heading, question=question, marks=marks))
    if not parts:
        parts = [AssignmentPart(heading="Answer", question=brief.strip(), marks=None)]
    return " ".join(reply.title.split())[:200], parts


def _stands_in(question: str, words: str) -> bool:
    """Line breaks and layout differ, so nearly all groups of three words must be there."""
    if f" {key(question)} " in words:
        return True
    each = key(question).split()
    groups = [" ".join(each[i : i + 3]) for i in range(len(each) - 2)]
    return bool(groups) and sum(f" {g} " in words for g in groups) >= 0.8 * len(groups)


def with_sections(
    parts: list[AssignmentPart], template: AssignmentTemplate
) -> list[AssignmentPart]:
    """Put the sections of the template around the questions."""
    ordered: list[AssignmentPart] = []
    for name in template.sections:
        if name == QUESTIONS:
            ordered += parts
        else:
            ordered.append(AssignmentPart(heading=name, question="", marks=None))
    if QUESTIONS not in template.sections:
        ordered += parts
    for position, part in enumerate(ordered, 1):
        part.position = position
    return ordered


# --- The answers -----------------------------------------------------------------------------


@dataclass
class Written:
    text: str
    viva: list[dict[str, str]]


def passages(
    db: Session, assignment: Assignment, questions: Sequence[str]
) -> dict[int, tuple[Passage, Hit]]:
    """Passages for these questions. The sheet itself explains nothing, so it is left out."""
    owner = assignment.user_id, assignment.course_id
    found: list[Hit] = []
    for question in questions:
        ranked = documents.rank(db, *owner, question[:1500], no_syllabus=True)
        hits = documents.load(db, owner[0], ranked[: PASSAGES * 2])
        found += [h for h in hits if h.material.id != assignment.material_id][:PASSAGES]
    return number(found)


def _finished(db: Session, assignment: Assignment, now: Sequence[uuid.UUID]) -> list[str]:
    """The other answers, so that a question can build on them."""
    others = db.scalars(
        select(AssignmentPart)
        .where(AssignmentPart.assignment_id == assignment.id, AssignmentPart.id.not_in(now))
        .order_by(AssignmentPart.position)
    )
    return [
        f'<finished name="{plain(p.heading)}">\n{plain(_unmarked(p.text))[:3000]}\n</finished>'
        for p in others
        if p.question and p.text
    ]


def write(db: Session, assignment: Assignment, parts: Sequence[AssignmentPart]) -> None:
    """Draft these parts and save them. The database is free while the LLM writes."""
    user_id, assignment_id = assignment.user_id, assignment.id
    course = db.get_one(Course, assignment.course_id)
    everything = f"{assignment.title} {assignment.brief}"
    found = passages(db, assignment, [p.question or everything for p in parts])
    shown = [
        show({n: p for n, (p, _) in found.items()}),
        f"<course>{plain(course.title)}</course>",
        f"<assignment>{plain(assignment.title)}</assignment>",
    ]
    if assignment.wish:
        shown.append(f"<wish>{plain(assignment.wish)}</wish>")
    if any(not p.question for p in parts):
        shown.append(f"<sheet>\n{plain(assignment.brief[:6000])}\n</sheet>")
    shown += _finished(db, assignment, [p.id for p in parts])
    for n, part in enumerate(parts, 1):
        marks = f' marks="{part.marks:g}"' if part.marks else ""
        if part.question:
            shown.append(f'<part id="{n}"{marks}>\n{plain(part.question)}\n</part>')
        else:
            shown.append(f'<part id="{n}" section="{plain(part.heading)}"></part>')
    ids = [p.id for p in parts]
    db.commit()

    instruction = _DRAFT
    if assignment.wish:
        instruction += "\nFollow the student's <wish> about the style and the content."
    reply = llm.ask(user_id, instruction, "\n\n".join(shown), DraftWritten)
    written = {w.part: w for w in reply.parts}

    act_as(db, user_id)
    # Two jobs for the same assignment must not give out the same source number.
    if (
        db.scalar(select(Assignment.id).where(Assignment.id == assignment_id).with_for_update())
        is None
    ):
        return
    for n, part_id in enumerate(ids, 1):
        row = db.get(AssignmentPart, part_id, populate_existing=True)
        if row is None or row.drafted is not None:
            continue
        answer = written.get(n)
        if answer is None or not any(p.text.strip() for p in answer.pieces):
            continue
        row.text = row.drafted = put_together(
            db, assignment_id, user_id, answer.pieces, answer.add_yourself, found
        )
        row.viva = [
            {"question": v.question.strip()[:500], "answer": v.answer.strip()[:1500]}
            for v in answer.viva[:3]
            if row.question and v.question.strip() and v.answer.strip()
        ]
    db.commit()
    act_as(db, user_id)


def write_again(db: Session, assignment: Assignment, part: AssignmentPart, wish: str) -> None:
    """Change one answer while the student waits. The old text can be brought back."""
    user_id, assignment_id, part_id = assignment.user_id, assignment.id, part.id
    question = part.question or f"{part.heading}: {assignment.title} {assignment.brief}"
    found = passages(db, assignment, [question, f"{wish} {question}"])
    material = "\n\n".join(
        [
            show({n: p for n, (p, _) in found.items()}),
            *_finished(db, assignment, [part.id]),
            f"<question>\n{plain(question[:6000])}\n</question>",
            f"<present_answer>\n{plain(_unmarked(part.text))}\n</present_answer>",
            f"<wish>{plain(wish)}</wish>",
        ]
    )
    old = part.text
    db.commit()

    reply = llm.ask(user_id, _AGAIN, material, AgainWritten, waiting=True)
    if not any(p.text.strip() for p in reply.pieces):
        raise llm.LlmUnavailable("empty answer")

    act_as(db, user_id)
    db.scalar(select(Assignment.id).where(Assignment.id == assignment_id).with_for_update())
    current = db.get(AssignmentPart, part_id, populate_existing=True)
    if current is None:
        return
    current.before = old if current.text == old else current.text
    current.text = current.drafted = put_together(
        db, assignment_id, user_id, reply.pieces, reply.add_yourself, found
    )
    db.flush()


def put_together(
    db: Session,
    assignment_id: uuid.UUID,
    user_id: uuid.UUID,
    written: Sequence[PieceWritten],
    add_yourself: Sequence[str],
    found: dict[int, tuple[Passage, Hit]],
) -> str:
    texts = []
    for piece in written:
        text = _unmarked(_sql(piece.text.strip())).strip()
        if not text:
            continue
        marks = []
        for c in piece.citations:
            if c.passage in found and found[c.passage][0].says(c.quote):
                marks.append(_source(db, assignment_id, user_id, found[c.passage][1], c.quote))
        if numbers := " ".join(f"[{n}]" for n in dict.fromkeys(m for m in marks if m)):
            last = text.rstrip().splitlines()[-1].strip()
            # A table or code has no place for a number, so it gets a line of its own.
            text += f"\nSource: {numbers}" if last.startswith(("```", "|")) else f" {numbers}"
        texts.append(text)
    for wanted in add_yourself[:5]:
        words = " ".join(re.sub(r"^\W*add:?\s+|[\[\]]", "", wanted, flags=re.I).split())
        if words:
            texts.append(f"[Add: {words[:200].rstrip('.')}]")
    return "\n\n".join(texts)


def _sql(text: str) -> str:
    """SQL that the LLM wrote as running text becomes a block, with one statement on each line."""
    block = re.fullmatch(r"```\w*\n(.*?)\n?```", text, re.S)
    code = (block.group(1) if block else text).strip()
    if not re.match(_STATEMENT, code) or not code.endswith(";"):
        return text
    # A semicolon inside quotes ends nothing.
    bits = re.split(r"('(?:[^']|'')*'|\"[^\"]*\")", code)
    bits[::2] = [re.sub(rf";[ \t]+(?={_STATEMENT})", ";\n", b) for b in bits[::2]]
    return f"```\n{''.join(bits)}\n```"


def _unmarked(text: str) -> str:
    """Only this code gives out source numbers. Brackets inside code stay."""
    bits = CODE.split(text)
    return "".join(b if i % 2 else re.sub(r" ?" + MARK.pattern, "", b) for i, b in enumerate(bits))


def _source(
    db: Session, assignment_id: uuid.UUID, user_id: uuid.UUID, hit: Hit, quote: str
) -> int | None:
    """The number of this quote in the assignment. A new quote gets the next number."""
    rows = db.scalars(
        select(AssignmentSource).where(
            AssignmentSource.assignment_id == assignment_id, AssignmentSource.user_id == user_id
        )
    ).all()
    quote = quote.strip()[:600]
    for row in rows:
        same_page = row.material_id == hit.material.id and row.page_no == hit.page.page_no
        if same_page and key(row.quote) == key(quote):
            return row.number
    # A document can be deleted while the LLM is writing.
    if not documents.load(db, user_id, [hit.chunk.id]):
        return None
    row = AssignmentSource(
        user_id=user_id,
        assignment_id=assignment_id,
        number=max((r.number for r in rows), default=0) + 1,
        material_id=hit.material.id,
        page_no=hit.page.page_no,
        page_label=hit.page.label,
        quote=quote,
    )
    db.add(row)
    db.flush()
    return row.number
