"""The course assistant. It answers from the student's documents and shows where from.

The LLM writes the answer. This code keeps a paragraph as "from your documents" only if it
quotes a passage that was really found, so an invented source is never shown.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import (
    Citation,
    Conversation,
    Depth,
    Material,
    Message,
    Speaker,
    Topic,
    TopicSource,
)
from app.db.session import act_as
from app.errors import AppError, NotFound
from app.platform import llm
from app.services import consents, documents
from app.services.documents import Hit
from app.services.passages import Passage, key, number, plain, show

PASSAGES = 8
PER_TOPIC = 3  # extra passages for each topic that the question names
TURNS = 6  # earlier messages sent along


class CitationAnswer(BaseModel):
    passage: int
    quote: str = Field(description="Exact words of the passage that support the paragraph")


class ParagraphAnswer(BaseModel):
    text: str
    citations: list[CitationAnswer]


class ChatAnswer(BaseModel):
    answered: bool = Field(description="True only if the passages answer the question")
    paragraphs: list[ParagraphAnswer]
    general: str | None = Field(description="Helpful knowledge that is not in the passages")


_RULES = """You help a student prepare for an exam. Answer the question at the end.
Use the passages of the student's own documents. Every paragraph must rest on them: cite each
passage it uses, with a quote copied exactly. When you compare things, cite a passage for each.
For steps, write one paragraph per step.
Put anything that is not in the passages, such as an example or a use you thought of yourself, in
"general" and never in a paragraph.
If the passages do not answer the question, set "answered" to false and leave the paragraphs empty.
Do not guess. "general" may then hold a short explanation from general knowledge, if the question
is about the subject of the course.
The earlier messages show what words such as "it" or "that" refer to.
Write plain text without Markdown."""

_DEPTH = {
    Depth.simple: "Explain simply, as to a beginner. Short sentences. Explain every term.",
    Depth.standard: "Explain at the level of the course.",
    Depth.advanced: "Explain in depth, with exact terms, conditions and limits.",
}


# --- Conversations ---------------------------------------------------------------------


def start(
    db: Session, user_id: uuid.UUID, course_id: uuid.UUID, topic: Topic | None, depth: Depth
) -> Conversation:
    if topic and topic.course_id != course_id:
        raise NotFound("Topic")
    row = Conversation(
        user_id=user_id,
        course_id=course_id,
        topic_id=topic.id if topic else None,
        title=topic.name[:120] if topic else "New conversation",
        depth=depth,
    )
    db.add(row)
    db.flush()
    return row


def list_all(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> Sequence[Conversation]:
    return db.scalars(
        select(Conversation)
        .where(Conversation.user_id == user_id, Conversation.course_id == course_id)
        .order_by(Conversation.created_at.desc())
        .limit(100)
    ).all()


def get(
    db: Session, user_id: uuid.UUID, conversation_id: uuid.UUID, lock: bool = False
) -> Conversation:
    query = select(Conversation).where(
        Conversation.id == conversation_id, Conversation.user_id == user_id
    )
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise NotFound("Conversation")
    return row


@dataclass
class MessageView:
    row: Message
    citations: list[tuple[Citation, str]] = field(default_factory=list)  # with the file's name


def read(db: Session, conversation: Conversation) -> list[MessageView]:
    mine = Message.conversation_id == conversation.id, Message.user_id == conversation.user_id
    rows = db.scalars(select(Message).where(*mine).order_by(Message.position))
    views = {row.id: MessageView(row) for row in rows}
    cited = db.execute(
        select(Citation, Material.name)
        .join(Material, Material.id == Citation.material_id)
        .join(Message, Message.id == Citation.message_id)
        .where(*mine)
        .order_by(Citation.paragraph, Material.name, Citation.page_no)
    )
    for citation, name in cited:
        views[citation.message_id].citations.append((citation, name))
    return list(views.values())


# --- Answering -------------------------------------------------------------------------


def ask(db: Session, conversation: Conversation, question: str) -> list[MessageView]:
    """Answer and save both messages together. Nothing is saved if the LLM does not answer."""
    user_id = conversation.user_id
    consents.require_ai(db, user_id)
    earlier = read(db, conversation)[-TURNS:]
    found = number(_find(db, conversation, question, earlier))
    db.commit()  # frees the database while the LLM writes

    material = "\n\n".join(
        [
            show({n: p for n, (p, _) in found.items()}),
            *(_turn(view.row) for view in earlier),
            f"<question>{plain(question)}</question>",
        ]
    )
    try:
        reply = llm.ask(
            user_id, f"{_RULES}\n{_DEPTH[conversation.depth]}", material, ChatAnswer, waiting=True
        )
    except llm.DailyLimitReached:
        raise AppError(
            429, "daily_limit", "Today's AI limit is used up. Try again tomorrow."
        ) from None
    except llm.LlmUnavailable:
        raise AppError(
            503, "ai_busy", "The AI service is busy or its free limit is used up. Try again later."
        ) from None

    act_as(db, user_id)
    conversation = get(db, user_id, conversation.id, lock=True)
    paragraphs, citations, general = _check(reply, found)
    last = db.scalar(
        select(func.max(Message.position)).where(Message.conversation_id == conversation.id)
    )
    base = {"user_id": user_id, "conversation_id": conversation.id}
    asked = Message(
        **base, position=(last or 0) + 1, speaker=Speaker.student, paragraphs=[question]
    )
    answer = Message(
        **base,
        position=(last or 0) + 2,
        speaker=Speaker.assistant,
        paragraphs=paragraphs,
        general=general,
    )
    db.add_all([asked, answer])
    if last is None and conversation.topic_id is None:
        conversation.title = " ".join(question.split())[:120]
    db.flush()
    # A document can be deleted while the LLM is writing.
    alive = {h.material.id for h in documents.load(db, user_id, [c[1].chunk.id for c in citations])}
    view = MessageView(answer)
    for paragraph, hit, quote in citations:
        if hit.material.id not in alive:
            raise AppError(409, "documents_changed", "A document changed meanwhile. Ask again.")
        row = Citation(
            user_id=user_id,
            message_id=answer.id,
            paragraph=paragraph,
            material_id=hit.material.id,
            page_no=hit.page.page_no,
            page_label=hit.page.label,
            quote=quote[:600],
        )
        db.add(row)
        view.citations.append((row, hit.material.name))
    db.flush()
    return [MessageView(asked), view]


def _turn(row: Message) -> str:
    text = "\n".join([*row.paragraphs, row.general or ""]).strip()
    return f'<earlier from="{row.speaker}">{plain(text[:2000])}</earlier>'


def _find(
    db: Session, conversation: Conversation, question: str, earlier: list[MessageView]
) -> list[Hit]:
    """Passages for the question, for its earlier question, and for every topic it names."""
    owner = conversation.user_id, conversation.course_id
    topics = db.scalars(
        select(Topic).where(Topic.user_id == owner[0], Topic.course_id == owner[1], ~Topic.removed)
    ).all()
    about = next((t for t in topics if t.id == conversation.topic_id), None)
    before = [v.row.paragraphs[0] for v in earlier if v.row.speaker == Speaker.student][-1:]
    searches = [f"{about.name} {question}" if about else question]
    # "Why is that?" finds nothing by itself, so the question before it is searched as well.
    searches += [f"{text} {question}" for text in before]
    chosen: list[uuid.UUID] = []
    for text in searches:
        chosen += documents.rank(db, *owner, text)[:PASSAGES]
    words = f" {key(question)} "
    named = [t for t in topics if t is about or f" {key(t.name)} " in words]
    for topic in named[:4]:
        chosen += db.scalars(
            select(TopicSource.chunk_id)
            .where(TopicSource.topic_id == topic.id, TopicSource.user_id == owner[0])
            .order_by(TopicSource.id)
            .limit(PER_TOPIC)
        ).all()
        if topic is not about:
            chosen += documents.rank(db, *owner, topic.name)[:PER_TOPIC]
    return documents.load(db, owner[0], list(dict.fromkeys(chosen)))


def _check(
    reply: ChatAnswer, found: dict[int, tuple[Passage, Hit]]
) -> tuple[list[str], list[tuple[int, Hit, str]], str | None]:
    """Keep paragraphs with a real quote. The rest is not from the documents."""
    paragraphs: list[str] = []
    citations: list[tuple[int, Hit, str]] = []
    unsupported: list[str] = []
    for item in reply.paragraphs if reply.answered else []:
        real: dict[int, str] = {}
        for c in item.citations:
            if c.passage in found and found[c.passage][0].says(c.quote):
                real.setdefault(c.passage, c.quote)
        if not item.text.strip():
            continue
        if real:
            citations += [(len(paragraphs), found[n][1], quote) for n, quote in real.items()]
            paragraphs.append(item.text.strip())
        else:
            unsupported.append(item.text.strip())
    general = [reply.general.strip()] if reply.general and reply.general.strip() else []
    # Without any support, a claimed answer is dropped, because it only pretends to be sourced.
    if paragraphs:
        general = unsupported + general
    return paragraphs, citations, "\n\n".join(general) or None
