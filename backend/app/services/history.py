"""What a student has done, newest first, put together from the records of all courses."""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    Assessment,
    Course,
    Material,
    Stage,
    StudyPlan,
    StudyTask,
    TaskStatus,
    Topic,
)
from app.services import assessments

MOST = 100  # of each kind
ACTIVITIES = {"read": "Read", "practice": "Practised", "revise": "Revised", "mock": "Mock exam"}


@dataclass
class Event:
    at: datetime
    kind: str
    course: Course
    text: str
    page: str


def _name(test: Assessment) -> str:
    if test.paper:
        return f"practice {test.paper.replace('_', ' ')}"
    return test.mode if test.mode == "quiz" else f"{test.mode} test"


def read(db: Session, user_id: uuid.UUID, course_id: uuid.UUID | None = None) -> list[Event]:
    mine = [Course.user_id == user_id]
    if course_id:
        mine.append(Course.id == course_id)
    events: list[Event] = []

    tests = db.execute(
        select(Assessment, Course)
        .join(Course, Course.id == Assessment.course_id)
        .where(*mine, Assessment.stage == Stage.finished)
        .order_by(Assessment.stage_at.desc())
        .limit(MOST)
    ).all()
    totals = assessments.totals(db, [t for t, _ in tests])
    for test, course in tests:
        _, marks, most = totals.get(test.id, (0, 0.0, 0.0))
        result = f": {100 * marks / most:.0f}%" if most else ""
        events.append(
            Event(
                test.submitted_at or test.stage_at,
                "test",
                course,
                f"Finished a {_name(test)}{result}",
                f"tests/{test.id}",
            )
        )

    for plan, course in db.execute(
        select(StudyPlan, Course)
        .join(Course, Course.id == StudyPlan.course_id)
        .where(*mine, StudyPlan.activated_at.is_not(None))
        .order_by(StudyPlan.activated_at.desc())
        .limit(MOST)
    ):
        events.append(
            Event(
                plan.activated_at or plan.created_at,
                "plan",
                course,
                f"Started plan {plan.version}",
                "plan",
            )
        )

    for task, topic, course in db.execute(
        select(StudyTask, Topic, Course)
        .join(StudyPlan, StudyPlan.id == StudyTask.plan_id)
        .join(Course, Course.id == StudyPlan.course_id)
        .outerjoin(Topic, Topic.id == StudyTask.topic_id)
        .where(*mine, StudyTask.status == TaskStatus.done, StudyTask.done_at.is_not(None))
        .order_by(StudyTask.done_at.desc())
        .limit(MOST)
    ):
        what = ACTIVITIES[task.activity] + (f" {topic.name}" if topic else "")
        events.append(Event(task.done_at or task.created_at, "task", course, what, "plan"))

    for material, course in db.execute(
        select(Material, Course)
        .join(Course, Course.id == Material.course_id)
        .where(*mine)
        .order_by(Material.created_at.desc())
        .limit(MOST)
    ):
        text = f"Uploaded {material.name}"
        page = f"materials/{material.id}"
        events.append(Event(material.created_at, "document", course, text, page))

    return sorted(events, key=lambda e: e.at, reverse=True)[:MOST]
