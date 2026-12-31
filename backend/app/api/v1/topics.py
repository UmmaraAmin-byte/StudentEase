import uuid

from fastapi import APIRouter

from app.api.deps import CurrentUser, Db
from app.api.v1.schemas import (
    ConflictOut,
    Coverage,
    LinkPatch,
    LinkRow,
    MapOut,
    MapStatus,
    PassageRef,
    SourceOut,
    TopicIn,
    TopicOut,
    TopicPatch,
)
from app.errors import AppError
from app.services import academics, topics
from app.services.documents import Hit

router = APIRouter(tags=["topics"])


def _passage(hit: Hit, quote: str) -> dict[str, object]:
    return {
        "material_id": hit.material.id,
        "material_name": hit.material.name,
        "page_no": hit.page.page_no,
        "page_label": hit.page.label,
        "quote": quote,
    }


def _topic_out(view: topics.TopicView) -> TopicOut:
    t = view.topic
    return TopicOut(
        id=t.id,
        name=t.name,
        parent_id=t.parent_id,
        in_syllabus=t.in_syllabus,
        exam_weight=t.exam_weight,
        edited=t.edited,
        coverage=Coverage(view.coverage),
        sources=[
            SourceOut.model_validate({**_passage(hit, s.quote), "concept": s.concept})
            for s, hit in view.sources
        ],
        conflicts=[
            ConflictOut(
                id=c.id,
                explanation=c.explanation,
                first=PassageRef.model_validate(_passage(a, c.quote_a)),
                second=PassageRef.model_validate(_passage(b, c.quote_b)),
            )
            for c, a, b in view.conflicts
        ],
    )


@router.post("/courses/{course_id}/map/build", status_code=202)
def build_map(course_id: uuid.UUID, user: CurrentUser, db: Db) -> MapStatus:
    academics.get_course(db, user.id, course_id)
    return MapStatus.model_validate(topics.start_build(db, user.id, course_id))


@router.get("/courses/{course_id}/map")
def read_map(course_id: uuid.UUID, user: CurrentUser, db: Db) -> MapOut:
    academics.get_course(db, user.id, course_id)
    view = topics.read_map(db, user.id, course_id)
    row = view.row
    return MapOut(
        status=row.status if row else None,
        error=row.error if row else None,
        built_at=row.built_at if row else None,
        from_syllabus=row.from_syllabus if row else False,
        outdated=view.outdated,
        topics=[_topic_out(t) for t in view.topics],
        links=[LinkRow.model_validate(link) for link in view.links],
    )


@router.post("/courses/{course_id}/topics", status_code=201)
def add_topic(course_id: uuid.UUID, body: TopicIn, user: CurrentUser, db: Db) -> TopicOut:
    academics.get_course(db, user.id, course_id)
    topic = topics.add_topic(db, user.id, course_id, body.name, body.exam_weight)
    return _topic_out(topics.TopicView(topic))


@router.patch("/topics/{topic_id}", status_code=204)
def change_topic(topic_id: uuid.UUID, body: TopicPatch, user: CurrentUser, db: Db) -> None:
    topic = topics.get_topic(db, user.id, topic_id)
    changes = body.model_dump(exclude_unset=True)
    if "name" in changes and changes["name"] is None:
        raise AppError(422, "invalid_input", "A topic needs a name", {"name": "Enter a name"})
    topics.change_topic(db, topic, changes)


@router.delete("/topics/{topic_id}", status_code=204)
def remove_topic(topic_id: uuid.UUID, user: CurrentUser, db: Db) -> None:
    topics.remove_topic(db, topics.get_topic(db, user.id, topic_id))


@router.patch("/topic-relationships/{link_id}")
def decide_link(link_id: uuid.UUID, body: LinkPatch, user: CurrentUser, db: Db) -> LinkRow:
    return LinkRow.model_validate(topics.decide_link(db, user.id, link_id, body.agrees))


@router.delete("/topic-conflicts/{conflict_id}", status_code=204)
def dismiss_conflict(conflict_id: uuid.UUID, user: CurrentUser, db: Db) -> None:
    """The student has checked it, or it was not a real conflict. It does not come back."""
    topics.dismiss_conflict(db, user.id, conflict_id)
