import uuid

from fastapi import APIRouter

from app.api.deps import CurrentUser, Db
from app.api.v1.schemas import (
    MasteryOut,
    MasteryPoint,
    NoticeOut,
    ReadinessOut,
    ReadinessPoint,
    TopicMastery,
)
from app.errors import NotFound
from app.services import academics, mastery, notices, readiness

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


@router.get("/courses/{course_id}/readiness")
def read_readiness(course_id: uuid.UUID, user: CurrentUser, db: Db) -> ReadinessOut | None:
    """Empty while the course has no topics."""
    course = academics.get_course(db, user.id, course_id)
    report = readiness.calculate(mastery.read(db, user.id, course_id))
    if report is None:
        return None
    past = readiness.history(db, user.id, course_id)
    return ReadinessOut(
        score=report.score,
        low=report.low,
        high=report.high,
        coverage=report.coverage,
        target=float(course.target_grade) if course.target_grade else None,
        missing=[t.name for t in report.missing],
        history=[ReadinessPoint.model_validate(r) for r in past],
    )


@router.get("/me/notifications")
def read_notifications(user: CurrentUser, db: Db) -> list[NoticeOut]:
    return [NoticeOut.model_validate(n) for n in notices.newest(db, user.id)]


@router.post("/me/notifications/read", status_code=204)
def read_all_notifications(user: CurrentUser, db: Db) -> None:
    notices.mark_read(db, user.id)


@router.patch("/notifications/{notice_id}", status_code=204)
def read_notification(notice_id: uuid.UUID, user: CurrentUser, db: Db) -> None:
    """Mark one message as read."""
    if not notices.mark_read(db, user.id, notice_id):
        raise NotFound("Notification")
