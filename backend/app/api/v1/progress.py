import uuid

from fastapi import APIRouter

from app.api.deps import CurrentUser, Db
from app.api.v1.schemas import MasteryOut, MasteryPoint, TopicMastery
from app.services import academics, mastery

router = APIRouter(tags=["progress"])


@router.get("/courses/{course_id}/mastery")
def read_mastery(course_id: uuid.UUID, user: CurrentUser, db: Db) -> MasteryOut:
    academics.get_course(db, user.id, course_id)
    views = mastery.read(db, user.id, course_id)
    past = mastery.history(db, user.id, course_id)
    return MasteryOut(
        outdated=mastery.is_outdated(db, user.id, course_id, views),
        model=mastery.model_name(db, views),
        answers_needed=mastery.ENOUGH,
        topics=[
            TopicMastery(
                topic_id=v.topic.id,
                name=v.topic.name,
                enough=v.enough,
                now=MasteryPoint.model_validate(v.now) if v.now else None,
                history=[MasteryPoint.model_validate(h) for h in past.get(v.topic.id, [])],
            )
            for v in views
        ],
    )
