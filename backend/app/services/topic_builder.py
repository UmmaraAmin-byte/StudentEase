"""Build the topic map with the LLM.

The LLM proposes. This code keeps only what it can check: every quote must really be in the
passage it names, and the learning order can have no circles.
"""

import re
import uuid
from collections import Counter
from dataclasses import dataclass, field

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Category, Chunk, Material, Page, Topic
from app.platform import llm
from app.services import documents

MAX_TOPICS = 80
SYLLABUS_CHARS = 40_000  # in one request
TOPICS_PER_REQUEST = 5
PASSAGES_PER_TOPIC = 8
PASSAGES_PER_DOCUMENT = 3


# --- What the LLM answers --------------------------------------------------------------


class TopicAnswer(BaseModel):
    name: str
    part_of: str | None = Field(description="Name of the larger topic in this list, if any")
    weight_percent: float | None = Field(description="Share of the exam, only if written")
    passage: int
    quote: str = Field(description="Exact words of the passage that name the topic")


class TopicList(BaseModel):
    topics: list[TopicAnswer]


class SourceAnswer(BaseModel):
    topic: int
    passage: int
    concept: str = Field(description="The idea this passage explains, in at most 8 words")
    quote: str = Field(description="One exact sentence of the passage that explains it")


class ConflictAnswer(BaseModel):
    topic: int
    passage_a: int
    quote_a: str
    passage_b: int
    quote_b: str
    explanation: str = Field(description="How the two statements disagree, in one sentence")


class SourceList(BaseModel):
    sources: list[SourceAnswer]
    conflicts: list[ConflictAnswer]


class OrderAnswer(BaseModel):
    learn_first: int
    then: int
    reason: str = Field(description="One short sentence")
    quote: str | None = Field(description="Exact words of a passage that state this order, if any")
    passage: int | None


class OrderList(BaseModel):
    links: list[OrderAnswer]


_FROM_SYLLABUS = """List the examinable topics of this course from its syllabus passages.
Use the syllabus's own words for names. Keep its order. Split a line that names several topics.
Leave out rules, dates, books, staff and grading. Give a weight only if the syllabus states one."""

_FROM_HEADINGS = """This course has no syllabus. List its main topics from the headings of its
documents. Use the headings' own words. Merge headings about the same topic. Leave out general
headings such as Introduction, Summary, References or Exercises. Never give a weight."""

_SOURCES = """Find which passages explain which topics.
Return a pair only if the passage teaches something about the topic. A passage that only names the
topic, such as a list of contents, does not count. Copy each quote exactly.
Also return conflicts: two passages that make statements about the same topic that cannot both be
true, such as different definitions, values or steps. Different wording, examples or depth is not
a conflict. Usually there are none."""

_ORDER = """Decide which topics a student must learn before others.
Return a link only if the second topic cannot be understood without the first. Leave out indirect
links and links that only follow the course order. Give a quote only if a passage states the order,
for example "requires" or "builds on". Otherwise leave quote and passage empty."""


# --- The result ------------------------------------------------------------------------


@dataclass
class NewTopic:
    name: str
    parent: str | None
    weight: float | None
    chunk_id: uuid.UUID | None


@dataclass
class NewSource:
    topic: str
    chunk_id: uuid.UUID
    concept: str
    quote: str


@dataclass
class NewConflict:
    topic: str
    chunk_a: uuid.UUID
    chunk_b: uuid.UUID
    quote_a: str
    quote_b: str
    explanation: str


@dataclass
class NewLink:
    first: str
    then: str
    reason: str
    chunk_id: uuid.UUID | None


@dataclass
class Draft:
    """Topics are named by `key` of the name they were found under."""

    from_syllabus: bool
    topics: dict[str, NewTopic]
    sources: list[NewSource] = field(default_factory=list)
    conflicts: list[NewConflict] = field(default_factory=list)
    links: list[NewLink] = field(default_factory=list)


class NothingToRead(Exception):
    pass


@dataclass
class Passage:
    id: uuid.UUID
    heading: str | None
    text: str
    material_id: uuid.UUID
    material: str

    @property
    def words(self) -> str:
        return key(f"{self.heading or ''} {self.text}")

    def says(self, quote: str) -> bool:
        return len(key(quote)) >= 3 and f" {key(quote)} " in f" {self.words} "

    def says_number(self, number: float) -> bool:
        return re.search(rf"(?<![\d.]){number:g}(?![\d.]*\d)", self.text) is not None


def key(text: str) -> str:
    """Letters and digits only, so line breaks, case and punctuation do not matter."""
    return " ".join(re.findall(r"\w+", text.lower()))


def _show(passages: dict[int, Passage]) -> str:
    return "\n\n".join(
        # Angle brackets in the text could end the passage early.
        f'<passage id="{n}">\n{_plain(p.heading or "")}\n{_plain(p.text)}\n</passage>'
        for n, p in passages.items()
    )


def _plain(text: str) -> str:
    return text.replace("<", "‹").replace(">", "›")


# --- Building --------------------------------------------------------------------------


def build(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> Draft:
    """Read the course and ask the LLM. Nothing is saved here."""
    syllabus = _passages(db, user_id, course_id, syllabus=True)
    draft = Draft(from_syllabus=bool(syllabus), topics={})
    if syllabus:
        for part in _split(syllabus):
            _find_topics(user_id, _FROM_SYLLABUS, part, draft)
    else:
        headings = _headings(_passages(db, user_id, course_id, syllabus=False))
        if headings:
            _find_topics(user_id, _FROM_HEADINGS, headings, draft)
    _apply_corrections(db, user_id, course_id, draft)
    if not draft.topics:
        raise NothingToRead
    _find_sources(db, user_id, course_id, draft)
    _find_order(user_id, draft, syllabus)
    return draft


def _apply_corrections(db: Session, user_id: uuid.UUID, course_id: uuid.UUID, draft: Draft) -> None:
    """Leave out removed topics, use the student's names, and add the student's own topics."""
    changed = db.scalars(
        select(Topic).where(Topic.user_id == user_id, Topic.course_id == course_id, Topic.edited)
    ).all()
    for topic in changed:
        if topic.removed:
            draft.topics.pop(topic.found_as, None)
            continue
        if topic.found_as != key(topic.name):
            draft.topics.pop(key(topic.name), None)
        found = draft.topics.setdefault(topic.found_as, NewTopic(topic.name, None, None, None))
        found.name = topic.name
    for new in draft.topics.values():
        if new.parent not in draft.topics:
            new.parent = None


def _passages(
    db: Session, user_id: uuid.UUID, course_id: uuid.UUID, syllabus: bool
) -> list[Passage]:
    rows = db.execute(
        select(Chunk.id, Chunk.heading, Chunk.text, Material.id, Material.name)
        .join(Page, Page.id == Chunk.page_id)
        .join(Material, Material.id == Page.material_id)
        .where(
            Chunk.user_id == user_id,
            Chunk.course_id == course_id,
            (Material.category == Category.syllabus) == syllabus,
        )
        .order_by(Material.folder, Material.name, Page.page_no, Chunk.position)
    )
    return [Passage(*row) for row in rows]


def _split(passages: list[Passage]) -> list[list[Passage]]:
    parts: list[list[Passage]] = [[]]
    size = 0
    for passage in passages:
        if size + len(passage.text) > SYLLABUS_CHARS and parts[-1]:
            parts.append([])
            size = 0
        parts[-1].append(passage)
        size += len(passage.text)
    return parts


def _headings(passages: list[Passage]) -> list[Passage]:
    """One entry for each different heading, or the start of the text where there is none."""
    found: dict[str, Passage] = {}
    for p in passages:
        words = p.heading or p.text[:120]
        found.setdefault(key(words), Passage(p.id, None, words, p.material_id, p.material))
    return list(found.values())[:400]


def _find_topics(
    user_id: uuid.UUID, instruction: str, passages: list[Passage], draft: Draft
) -> None:
    shown = dict(enumerate(passages, 1))
    answer = llm.ask(user_id, instruction, _show(shown), TopicList)
    for item in answer.topics:
        name = " ".join(item.name.split())[:200]
        passage = shown.get(item.passage)
        if not key(name) or key(name) in draft.topics or passage is None:
            continue
        if not passage.says(item.quote) or len(draft.topics) >= MAX_TOPICS:
            continue
        weight = item.weight_percent
        # A weight counts only if its number is really in the passage.
        if weight is None or not 0 < weight <= 100 or not passage.says_number(weight):
            weight = None
        parent = key(item.part_of) if item.part_of else None
        draft.topics[key(name)] = NewTopic(name, parent, weight, passage.id)
    for own, topic in draft.topics.items():
        # Two levels are enough, and a topic cannot be part of itself.
        above = draft.topics.get(topic.parent or "")
        if above is None or topic.parent == own or above.parent:
            topic.parent = None


def _find_sources(db: Session, user_id: uuid.UUID, course_id: uuid.UUID, draft: Draft) -> None:
    keys = list(draft.topics)
    for start in range(0, len(keys), TOPICS_PER_REQUEST):
        group = dict(enumerate(keys[start : start + TOPICS_PER_REQUEST], 1))
        chosen: dict[uuid.UUID, Passage] = {}
        for topic_key in group.values():
            topic = draft.topics[topic_key]
            parent = draft.topics[topic.parent].name if topic.parent else ""
            for passage in _candidates(db, user_id, course_id, f"{parent} {topic.name}".strip()):
                chosen[passage.id] = passage
        if not chosen:
            continue
        shown = dict(enumerate(chosen.values(), 1))
        names = "\n".join(
            f'<topic id="{n}">{_plain(draft.topics[k].name)}</topic>' for n, k in group.items()
        )
        answer = llm.ask(user_id, _SOURCES, f"{names}\n\n{_show(shown)}", SourceList)
        seen = set()
        for item in answer.sources:
            at = shown.get(item.passage)
            if item.topic not in group or at is None or not at.says(item.quote):
                continue
            if (item.topic, at.id) not in seen:
                seen.add((item.topic, at.id))
                draft.sources.append(
                    NewSource(group[item.topic], at.id, item.concept[:200], item.quote[:600])
                )
        for c in answer.conflicts:
            a, b = shown.get(c.passage_a), shown.get(c.passage_b)
            if c.topic not in group or a is None or b is None:
                continue
            if a.says(c.quote_a) and b.says(c.quote_b) and key(c.quote_a) != key(c.quote_b):
                draft.conflicts.append(
                    NewConflict(
                        group[c.topic],
                        a.id,
                        b.id,
                        c.quote_a[:600],
                        c.quote_b[:600],
                        c.explanation[:500],
                    )
                )


def _candidates(
    db: Session, user_id: uuid.UUID, course_id: uuid.UUID, question: str
) -> list[Passage]:
    """The best passages, but not all from one long book."""
    per_document: Counter[uuid.UUID] = Counter()
    chosen = []
    ranked = documents.rank(db, user_id, course_id, question, no_syllabus=True)
    for hit in documents.load(db, user_id, ranked):
        per_document[hit.material.id] += 1
        if per_document[hit.material.id] <= PASSAGES_PER_DOCUMENT:
            c = hit.chunk
            chosen.append(Passage(c.id, c.heading, c.text, hit.material.id, hit.material.name))
    return chosen[:PASSAGES_PER_TOPIC]


def _find_order(user_id: uuid.UUID, draft: Draft, syllabus: list[Passage]) -> None:
    keys = dict(enumerate(draft.topics, 1))
    if len(keys) < 2:
        return
    shown = dict(enumerate(_split(syllabus)[0], 1)) if syllabus else {}
    names = "\n".join(
        f'<topic id="{n}">{_plain(draft.topics[k].name)}</topic>' for n, k in keys.items()
    )
    answer = llm.ask(user_id, _ORDER, f"{names}\n\n{_show(shown)}", OrderList)
    links = []
    for item in answer.links:
        if item.learn_first not in keys or item.then not in keys:
            continue
        at = shown.get(item.passage or 0)
        stated = at is not None and item.quote is not None and at.says(item.quote)
        links.append(
            NewLink(
                keys[item.learn_first],
                keys[item.then],
                item.reason[:300],
                at.id if at and stated else None,
            )
        )
    # Links with evidence are placed first, so a guess never pushes one out.
    links.sort(key=lambda link: link.chunk_id is None)
    draft.links = links


def makes_circle[T](links: set[tuple[T, T]], first: T, then: T) -> bool:
    """Would "first before then" lead back to itself?"""
    reached, waiting = set(), [then]
    while waiting:
        at = waiting.pop()
        if at == first:
            return True
        if at not in reached:
            reached.add(at)
            waiting += [b for a, b in links if a == at]
    return False
