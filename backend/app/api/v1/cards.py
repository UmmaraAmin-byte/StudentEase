import uuid

from fastapi import APIRouter

from app.api.deps import CurrentUser, Db
from app.api.v1.schemas import CardDue, CardIn, CardOut, CardsWaiting, DeckOut, PassageRef
from app.db.models import QuestionType
from app.services import academics, cards
from app.services.cards import LEARNED, Mistake, Note

router = APIRouter(tags=["cards"])


def _card(card: Mistake | Note) -> CardOut:
    learned = card.state is not None and card.state.step >= LEARNED
    if isinstance(card, Note):
        return CardOut(
            topic_id=card.topic.id,
            chunk_id=card.source.chunk_id,
            topic=card.topic.name,
            front=card.source.concept,
            answer=card.source.quote,
            learned=learned,
            source=PassageRef(
                material_id=card.hit.material.id,
                material_name=card.hit.material.name,
                page_no=card.hit.page.page_no,
                page_label=card.hit.page.label,
                quote=card.source.quote,
            ),
        )
    q, given = card.question, card.answer.text.strip()
    chosen = q.type in (QuestionType.mcq, QuestionType.true_false)
    answer = " or ".join(q.answer_key) if q.answer_key else "\n".join(q.rubric)
    if q.type == QuestionType.mcq:
        answer = q.options[int(q.answer_key[0])]
        given = q.options[int(given)] if given else ""
    return CardOut(
        question_id=q.id,
        topic_id=card.topic.id,
        topic=card.topic.name,
        type=q.type,
        front=q.body,
        options=q.options,
        key=q.answer_key[0] if chosen else None,
        answer=answer,
        explanation=q.explanation,
        given=given or None,
        misconception=card.answer.misconception,
        learned=learned,
        source=PassageRef(
            material_id=card.material.id,
            material_name=card.material.name,
            page_no=q.page_no,
            page_label=q.page_label,
            quote=q.quote,
        )
        if card.material
        else None,
    )


@router.get("/courses/{course_id}/cards")
def read_cards(course_id: uuid.UUID, user: CurrentUser, db: Db) -> DeckOut:
    """The cards to do now."""
    academics.get_course(db, user.id, course_id)
    deck = cards.deck(db, user, course_id)
    return DeckOut(
        today=[_card(c) for c in deck.today],
        waiting=deck.waiting,
        learned=deck.learned,
        total=deck.total,
    )


@router.post("/courses/{course_id}/cards")
def review_card(course_id: uuid.UUID, body: CardIn, user: CurrentUser, db: Db) -> CardDue:
    course = academics.get_course(db, user.id, course_id)
    state = cards.review(
        db, user, course, body.question_id, body.topic_id, body.chunk_id, body.right
    )
    return CardDue(due_on=state.due_on)


@router.get("/courses/{course_id}/mistakes")
def read_mistakes(course_id: uuid.UUID, user: CurrentUser, db: Db) -> list[CardOut]:
    """Every wrong answer of the course, newest first."""
    academics.get_course(db, user.id, course_id)
    return [_card(m) for m in cards.mistakes(db, user.id, course_id)]


@router.get("/me/cards")
def read_waiting(user: CurrentUser, db: Db) -> list[CardsWaiting]:
    return [
        CardsWaiting(course_id=course.id, course=course.title, waiting=n)
        for course, n in cards.waiting(db, user)
    ]
