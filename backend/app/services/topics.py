"""The topic map: saving a new build, reading it, and the student's corrections."""

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, exists, func, or_, select
from sqlalchemy.orm import Session

from app.db.models import (
    Chunk,
    CourseMap,
    LinkStatus,
    Question,
    Status,
    Topic,
    TopicConflict,
    TopicRelationship,
    TopicSource,
)
from app.db.session import act_as
from app.errors import AppError, NotFound
from app.services import consents, documents
from app.services.passages import key
from app.services.topic_builder import Draft, makes_circle

log = logging.getLogger("examready")
STUCK_AFTER = timedelta(minutes=30)
ENOUGH_PASSAGES = 2


def find_map(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> CourseMap | None:
    return db.scalar(
        select(CourseMap).where(CourseMap.user_id == user_id, CourseMap.course_id == course_id)
    )


def start_build(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> CourseMap:
    consents.require_ai(db, user_id)
    if not db.scalar(
        select(exists().where(Chunk.course_id == course_id, Chunk.user_id == user_id))
    ):
        raise AppError(409, "no_documents", "Upload course documents first")
    row = find_map(db, user_id, course_id)
    if row is None:
        row = CourseMap(user_id=user_id, course_id=course_id)
        db.add(row)
    elif (
        row.status in (Status.queued, Status.processing)
        and row.status_at > datetime.now(UTC) - STUCK_AFTER
    ):
        return row
    set_status(row, Status.queued)
    db.commit()
    act_as(db, user_id)
    from app.workers import tasks

    try:
        tasks.build_map.delay(str(user_id), str(course_id))
    except tasks.QUEUE_ERRORS:
        log.exception("The job queue is not reachable")
        set_status(row, Status.failed, "The map could not be started. Try again.")
    db.flush()
    db.refresh(row)
    return row


def set_status(row: CourseMap, status: Status, error: str | None = None) -> None:
    row.status, row.error, row.status_at = status, error, datetime.now(UTC)


def save(db: Session, row: CourseMap, draft: Draft) -> None:
    """Put a new build in place. Matching topics keep their ID and the student's changes."""
    user_id, course_id = row.user_id, row.course_id
    old = {t.found_as: t for t in _topics(db, user_id, course_id, with_removed=True)}
    kept: dict[str, Topic] = {}
    for position, (name_key, new) in enumerate(draft.topics.items()):
        topic = old.get(name_key)
        if topic is None:
            topic = Topic(user_id=user_id, course_id=course_id, found_as=name_key)
            db.add(topic)
        if not topic.edited:
            topic.removed = False
            topic.name, topic.exam_weight = new.name, new.weight
            topic.in_syllabus = draft.from_syllabus
            topic.position, topic.chunk_id = position, new.chunk_id
        kept[name_key] = topic
    db.flush()
    asked = set(
        db.scalars(
            select(Question.topic_id).where(
                Question.user_id == user_id, Question.course_id == course_id
            )
        )
    )
    for name_key, topic in old.items():
        if name_key not in kept and not topic.edited and not topic.removed:
            # Test results still need the name of the topic.
            if topic.id in asked:
                topic.removed = True
            else:
                db.delete(topic)
    for name_key, new in draft.topics.items():
        if not kept[name_key].edited:
            kept[name_key].parent_id = kept[new.parent].id if new.parent else None
    db.flush()

    mine = select(Topic.id).where(Topic.user_id == user_id, Topic.course_id == course_id)
    db.execute(delete(TopicSource).where(TopicSource.topic_id.in_(mine)))
    db.execute(
        delete(TopicConflict).where(TopicConflict.topic_id.in_(mine), ~TopicConflict.dismissed)
    )
    db.execute(
        delete(TopicRelationship).where(
            TopicRelationship.from_topic.in_(mine), ~TopicRelationship.decided
        )
    )
    # A passage can disappear while the LLM is working, if its document is deleted.
    alive = set(
        db.scalars(select(Chunk.id).where(Chunk.user_id == user_id, Chunk.course_id == course_id))
    )
    db.add_all(
        TopicSource(
            user_id=user_id,
            topic_id=kept[s.topic].id,
            chunk_id=s.chunk_id,
            concept=s.concept,
            quote=s.quote,
        )
        for s in draft.sources
        if s.chunk_id in alive
    )
    dismissed = {
        frozenset((c.chunk_a, c.chunk_b))
        for c in db.scalars(select(TopicConflict).where(TopicConflict.topic_id.in_(mine)))
    }
    for c in draft.conflicts:
        pair = frozenset((c.chunk_a, c.chunk_b))
        if pair <= alive and pair not in dismissed:
            db.add(
                TopicConflict(
                    user_id=user_id,
                    topic_id=kept[c.topic].id,
                    chunk_a=c.chunk_a,
                    chunk_b=c.chunk_b,
                    quote_a=c.quote_a,
                    quote_b=c.quote_b,
                    explanation=c.explanation,
                )
            )
    decided = db.scalars(select(TopicRelationship).where(TopicRelationship.from_topic.in_(mine)))
    known = {(r.from_topic, r.to_topic): r.status for r in decided}
    links = {pair for pair, status in known.items() if status != LinkStatus.rejected}
    for link in draft.links:
        first, then = kept[link.first].id, kept[link.then].id
        if (first, then) in known or makes_circle(links, first, then):
            continue
        links.add((first, then))
        known[first, then] = LinkStatus.inferred
        stated = link.chunk_id in alive
        db.add(
            TopicRelationship(
                user_id=user_id,
                from_topic=first,
                to_topic=then,
                status=LinkStatus.confirmed if stated else LinkStatus.inferred,
                reason=link.reason,
                chunk_id=link.chunk_id if stated else None,
            )
        )
    row.from_syllabus = draft.from_syllabus
    # When reading began, so that a document added meanwhile counts as new.
    row.built_at = row.status_at
    set_status(row, Status.ready)
    db.flush()


# --- Reading ---------------------------------------------------------------------------


@dataclass
class TopicView:
    topic: Topic
    sources: list[tuple[TopicSource, documents.Hit]] = field(default_factory=list)
    conflicts: list[tuple[TopicConflict, documents.Hit, documents.Hit]] = field(
        default_factory=list
    )
    has_parts: bool = False

    @property
    def coverage(self) -> str:
        """Counted from what is there now, so deleting a lecture shows a gap at once."""
        if self.has_parts and not self.sources:
            return "in_parts"
        if not self.sources:
            return "missing"
        return "covered" if len(self.sources) >= ENOUGH_PASSAGES else "thin"


@dataclass
class MapView:
    row: CourseMap | None
    outdated: bool
    topics: list[TopicView]
    links: Sequence[TopicRelationship]


def _topics(
    db: Session, user_id: uuid.UUID, course_id: uuid.UUID, with_removed: bool = False
) -> Sequence[Topic]:
    query = select(Topic).where(Topic.user_id == user_id, Topic.course_id == course_id)
    if not with_removed:
        query = query.where(~Topic.removed)
    return db.scalars(query.order_by(Topic.position, Topic.created_at)).all()


def read_map(db: Session, user_id: uuid.UUID, course_id: uuid.UUID) -> MapView:
    row = find_map(db, user_id, course_id)
    views = {t.id: TopicView(t) for t in _topics(db, user_id, course_id)}
    for view in views.values():
        parent = views.get(view.topic.parent_id) if view.topic.parent_id else None
        if parent:
            parent.has_parts = True
    sources = db.scalars(
        select(TopicSource).where(TopicSource.user_id == user_id, TopicSource.topic_id.in_(views))
    ).all()
    conflicts = db.scalars(
        select(TopicConflict).where(
            TopicConflict.user_id == user_id,
            TopicConflict.topic_id.in_(views),
            ~TopicConflict.dismissed,
        )
    ).all()
    wanted = {s.chunk_id for s in sources} | {i for c in conflicts for i in (c.chunk_a, c.chunk_b)}
    hits = {h.chunk.id: h for h in documents.load(db, user_id, list(wanted))}
    for s in sources:
        views[s.topic_id].sources.append((s, hits[s.chunk_id]))
    for c in conflicts:
        views[c.topic_id].conflicts.append((c, hits[c.chunk_a], hits[c.chunk_b]))
    for view in views.values():
        view.sources.sort(key=lambda s: (s[1].material.name, s[1].page.page_no))
    links = db.scalars(
        select(TopicRelationship).where(
            TopicRelationship.user_id == user_id,
            TopicRelationship.from_topic.in_(views),
            TopicRelationship.to_topic.in_(views),
        )
    ).all()
    # In the order of the topics, so that the list does not change between two readings.
    place = {id_: i for i, id_ in enumerate(views)}
    links = sorted(links, key=lambda r: (place[r.from_topic], place[r.to_topic]))
    outdated = (
        row is not None
        and row.built_at is not None
        and bool(
            db.scalar(
                select(
                    exists().where(
                        Chunk.user_id == user_id,
                        Chunk.course_id == course_id,
                        Chunk.created_at > row.built_at,
                    )
                )
            )
        )
    )
    return MapView(row, outdated, list(views.values()), links)


# --- Corrections -----------------------------------------------------------------------


def get_topic(db: Session, user_id: uuid.UUID, topic_id: uuid.UUID) -> Topic:
    row = db.scalar(
        select(Topic).where(Topic.id == topic_id, Topic.user_id == user_id, ~Topic.removed)
    )
    if row is None:
        raise NotFound("Topic")
    return row


def _refuse_same_name(
    db: Session, user_id: uuid.UUID, course_id: uuid.UUID, name: str, own: uuid.UUID | None
) -> None:
    for topic in _topics(db, user_id, course_id):
        if topic.id != own and key(topic.name) == key(name):
            message = "This course already has that topic"
            raise AppError(409, "topic_exists", message, {"name": message})


def add_topic(
    db: Session, user_id: uuid.UUID, course_id: uuid.UUID, name: str, weight: float | None
) -> Topic:
    _refuse_same_name(db, user_id, course_id, name, None)
    last = db.scalar(select(func.max(Topic.position)).where(Topic.course_id == course_id))
    # A topic that was removed earlier comes back, so the next build does not hide it.
    for old in _topics(db, user_id, course_id, with_removed=True):
        if key(old.name) == key(name):
            old.removed, old.name, old.exam_weight, old.edited = False, name, weight, True
            db.flush()
            return old
    topic = Topic(
        user_id=user_id,
        course_id=course_id,
        name=name,
        found_as=key(name)[:200],
        exam_weight=weight,
        position=(last or 0) + 1,
        # The student says it is in the exam, so missing material counts as a gap.
        in_syllabus=True,
        edited=True,
    )
    db.add(topic)
    db.flush()
    return topic


def change_topic(db: Session, topic: Topic, changes: dict[str, object]) -> None:
    if "name" in changes:
        _refuse_same_name(db, topic.user_id, topic.course_id, str(changes["name"]), topic.id)
    for name, value in changes.items():
        setattr(topic, name, value)
    topic.edited = True
    db.flush()


def remove_topic(db: Session, topic: Topic) -> None:
    """The row stays, so that the next build does not bring the topic back."""
    topic.removed = topic.edited = True
    db.execute(delete(TopicSource).where(TopicSource.topic_id == topic.id))
    db.execute(delete(TopicConflict).where(TopicConflict.topic_id == topic.id))
    db.execute(
        delete(TopicRelationship).where(
            or_(TopicRelationship.from_topic == topic.id, TopicRelationship.to_topic == topic.id)
        )
    )
    for part in db.scalars(select(Topic).where(Topic.parent_id == topic.id)):
        part.parent_id = None
    db.flush()


def decide_link(
    db: Session, user_id: uuid.UUID, link_id: uuid.UUID, agrees: bool
) -> TopicRelationship:
    link = db.scalar(
        select(TopicRelationship).where(
            TopicRelationship.id == link_id, TopicRelationship.user_id == user_id
        )
    )
    if link is None:
        raise NotFound("Link")
    if agrees and link.status == LinkStatus.rejected:
        course_id = select(Topic.course_id).where(Topic.id == link.from_topic).scalar_subquery()
        others = db.execute(
            select(TopicRelationship.from_topic, TopicRelationship.to_topic)
            .join(Topic, Topic.id == TopicRelationship.from_topic)
            .where(Topic.course_id == course_id, TopicRelationship.status != LinkStatus.rejected)
        )
        if makes_circle({(a, b) for a, b in others}, link.from_topic, link.to_topic):
            raise AppError(409, "circle", "These topics would then each need the other first")
    link.status = LinkStatus.confirmed if agrees else LinkStatus.rejected
    link.decided = True
    db.flush()
    return link


def dismiss_conflict(db: Session, user_id: uuid.UUID, conflict_id: uuid.UUID) -> None:
    row = db.scalar(
        select(TopicConflict).where(
            TopicConflict.id == conflict_id, TopicConflict.user_id == user_id
        )
    )
    if row is None:
        raise NotFound("Conflict")
    row.dismissed = True
    db.flush()
