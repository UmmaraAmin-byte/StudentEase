import uuid

from fastapi import APIRouter

from app.api.deps import CurrentUser, Db
from app.api.v1.schemas import (
    ConversationIn,
    ConversationOut,
    ConversationPatch,
    MessageIn,
    MessageOut,
    ParagraphOut,
    PassageRef,
)
from app.db.models import Conversation
from app.services import academics, assistant, topics

router = APIRouter(tags=["assistant"])


def _message_out(view: assistant.MessageView) -> MessageOut:
    row = view.row
    sources: list[list[PassageRef]] = [[] for _ in row.paragraphs]
    for c, name in view.citations:
        sources[c.paragraph].append(
            PassageRef(
                material_id=c.material_id,
                material_name=name,
                page_no=c.page_no,
                page_label=c.page_label,
                quote=c.quote,
            )
        )
    return MessageOut(
        id=row.id,
        speaker=row.speaker,
        paragraphs=[
            ParagraphOut(text=text, sources=found)
            for text, found in zip(row.paragraphs, sources, strict=True)
        ],
        general=row.general,
    )


@router.get("/courses/{course_id}/conversations", response_model=list[ConversationOut])
def list_conversations(course_id: uuid.UUID, user: CurrentUser, db: Db) -> object:
    academics.get_course(db, user.id, course_id)
    return assistant.list_all(db, user.id, course_id)


@router.post("/courses/{course_id}/conversations", status_code=201, response_model=ConversationOut)
def start_conversation(
    course_id: uuid.UUID, body: ConversationIn, user: CurrentUser, db: Db
) -> Conversation:
    academics.get_course(db, user.id, course_id)
    topic = topics.get_topic(db, user.id, body.topic_id) if body.topic_id else None
    return assistant.start(db, user.id, course_id, topic, body.depth)


@router.patch("/conversations/{conversation_id}", response_model=ConversationOut)
def change_conversation(
    conversation_id: uuid.UUID, body: ConversationPatch, user: CurrentUser, db: Db
) -> Conversation:
    """The new depth applies to later answers."""
    row = assistant.get(db, user.id, conversation_id)
    row.depth = body.depth
    db.flush()
    return row


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: uuid.UUID, user: CurrentUser, db: Db) -> None:
    db.delete(assistant.get(db, user.id, conversation_id))


@router.get("/conversations/{conversation_id}/messages")
def list_messages(conversation_id: uuid.UUID, user: CurrentUser, db: Db) -> list[MessageOut]:
    row = assistant.get(db, user.id, conversation_id)
    return [_message_out(view) for view in assistant.read(db, row)]


@router.post("/conversations/{conversation_id}/messages", status_code=201)
def ask(conversation_id: uuid.UUID, body: MessageIn, user: CurrentUser, db: Db) -> list[MessageOut]:
    """Returns the saved question and its answer."""
    row = assistant.get(db, user.id, conversation_id)
    return [_message_out(view) for view in assistant.ask(db, row, body.text)]
