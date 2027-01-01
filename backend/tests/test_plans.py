"""Tasks after the plan is active: doing, moving, missing, undoing, and the daily check."""

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import update

from app.db.models import StudyTask, User
from app.services import plans
from app.workers import tasks
from tests.conftest import Student
from tests.test_agents import (  # noqa: F401 - fixtures
    course,
    examiner,
    leader,
    plan_of,
    ready,
    set_exam,
    with_plan,
)
from tests.test_assessments import begin, database, play


def check(student: Student) -> None:
    tasks.check_all_plans.delay()


def notices(student: Student) -> list[dict]:
    return student.get("me/notifications").json()


def move_back(student: Student, ids: list[str], days: int = 1) -> None:
    """As if these tasks had been planned for an earlier day."""
    with database(student) as db:
        db.execute(
            update(StudyTask)
            .where(StudyTask.id.in_([uuid.UUID(i) for i in ids]))
            .values(due_on=date.today() - timedelta(days=days))
        )
        db.commit()


def used(plan: dict) -> dict[str, int]:
    found: dict[str, int] = {}
    for t in plan["tasks"]:
        if t["status"] != "skipped":
            found[t["due_on"]] = found.get(t["due_on"], 0) + t["minutes"]
    return found


def test_a_missed_task_is_flagged_and_moved_to_a_free_day(student, ready) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    before = with_plan(student, ready)
    missed = before["tasks"][0]
    move_back(student, [missed["id"]])
    check(student)
    after = plan_of(student, ready)["active"]
    [task] = [t for t in after["tasks"] if t["id"] == missed["id"]]
    assert task["missed_on"] == str(date.today() - timedelta(days=1))
    assert str(date.today()) <= task["due_on"] < after["exam_on"]
    assert max(used(after).values()) <= 120
    [told] = [n for n in notices(student) if n["type"] == "tasks_moved"]
    assert "1 missed task moved" in told["body"]
    # The check runs every hour. Nothing happens twice.
    check(student)
    assert plan_of(student, ready)["active"] == after
    assert len([n for n in notices(student) if n["type"] == "tasks_moved"]) == 1


def test_many_missed_tasks_need_a_decision(student, ready) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    before = with_plan(student, ready)
    move_back(student, [t["id"] for t in before["tasks"][: len(before["tasks"]) // 2]])
    check(student)
    check(student)
    page = plan_of(student, ready)
    assert page["active"]["id"] == before["id"]  # still the old one
    assert "missed tasks" in page["proposal"]["reason"]
    [waiting] = student.get("approvals").json()
    assert waiting["execution_id"] is None
    student.post(f"approvals/{waiting['id']}", json={"approve": True})
    page = plan_of(student, ready)
    assert page["active"]["version"] == 2 and page["proposal"] is None
    assert all(t["due_on"] >= str(date.today()) for t in page["active"]["tasks"])


def test_a_missed_day_follows_the_students_time_zone(student, ready) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    late = datetime(2027, 1, 10, 22, 0, tzinfo=UTC)
    assert plans.local(User(time_zone="Asia/Karachi"), late) == date(2027, 1, 11)
    assert plans.local(User(time_zone="America/Lima"), late) == date(2027, 1, 10)


def test_doing_and_undoing(student, ready) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    first = with_plan(student, ready)
    assert student.post(f"courses/{ready}/plan/undo").status_code == 409
    move_back(student, [t["id"] for t in first["tasks"][: len(first["tasks"]) // 2]])
    check(student)
    [waiting] = student.get("approvals").json()
    student.post(f"approvals/{waiting['id']}", json={"approve": True})
    assert plan_of(student, ready)["can_undo"] is True
    assert student.post(f"courses/{ready}/plan/undo").json()["id"] == first["id"]
    page = plan_of(student, ready)
    assert page["active"]["id"] == first["id"] and page["can_undo"] is False


def test_work_on_the_new_plan_cannot_be_undone(student, ready) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    first = with_plan(student, ready)
    move_back(student, [t["id"] for t in first["tasks"][: len(first["tasks"]) // 2]])
    check(student)
    [waiting] = student.get("approvals").json()
    student.post(f"approvals/{waiting['id']}", json={"approve": True})
    task = plan_of(student, ready)["active"]["tasks"][0]
    student.patch(f"study-tasks/{task['id']}", json={"status": "done"})
    r = student.post(f"courses/{ready}/plan/undo")
    assert r.status_code == 409 and r.json()["error"]["code"] == "work_done"


def test_a_ticked_task_is_only_proven_by_answers(student, ready, leader) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    active = with_plan(student, ready)
    task = next(t for t in active["tasks"] if t["topic"] == "Unit testing")
    done = student.patch(f"study-tasks/{task['id']}", json={"status": "done"}).json()
    assert done["status"] == "done" and done["proven"] is False
    test = begin(student, ready, mode="quiz", level="medium", question_count=8)
    play(student, test, [True] * 8)
    with database(student) as db:
        plan = plans.current(db, uuid.UUID(student.get("me").json()["id"]), uuid.UUID(ready))
        assert plan
        proven = {str(t.id) for t in plans.check_done(db, plan.user_id, plan) if t.proven}
    assert task["id"] in proven


def test_a_quiz_does_the_practice_that_was_planned(student, ready, leader) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    active = with_plan(student, ready)
    test = begin(student, ready, mode="quiz", level="medium", question_count=8)
    play(student, test, [True] * 8)
    with database(student) as db:
        rows = [db.get(StudyTask, uuid.UUID(t["id"])) for t in active["tasks"]]
    done = [t for t in rows if t and t.status == "done"]
    assert {t.activity for t in done} == {"practice"} and all(t.proven for t in done)
    assert len(done) == 2  # one for each topic of the quiz


@pytest.mark.parametrize("day,words", [(-1, "from today"), (20, "before the exam")])
def test_a_task_cannot_move_outside_the_plan(student, ready, day, words) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    task = with_plan(student, ready)["tasks"][0]
    due = str(date.today() + timedelta(days=day))
    r = student.patch(f"study-tasks/{task['id']}", json={"due_on": due})
    assert r.status_code == 422 and words in r.json()["error"]["fields"]["due_on"]


def test_a_full_day_takes_no_more_tasks(student, ready) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    active = with_plan(student, ready)
    student.patch("me", json={"daily_minutes": 30})
    minutes = used(active)
    first, last = active["tasks"][0], active["tasks"][-1]
    full = next(d for d in minutes if minutes[d] >= 30 and d != first["due_on"])
    r = student.patch(f"study-tasks/{first['id']}", json={"due_on": full})
    assert r.status_code == 422 and "no free study time" in r.text
    free = next(
        str(d)
        for i in range(1, 19)
        if minutes.get(str(d := date.fromisoformat(first["due_on"]) + timedelta(days=i)), 0) == 0
    )
    r = student.patch(f"study-tasks/{first['id']}", json={"due_on": free})
    assert r.status_code == 200 and r.json()["due_on"] == free
    assert last and plan_of(student, ready)["outdated"] is True  # the daily time changed


def test_two_courses_share_the_day(student, ready) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    """A second plan gets only the minutes that the first one leaves."""
    student.patch("me", json={"daily_minutes": 45})
    first = with_plan(student, ready)
    other = student.course(student.get("semesters").json()["items"][0]["id"], title="Databases")[
        "id"
    ]
    for name in ("SQL", "Indexes", "Joins"):
        student.post(f"courses/{other}/topics", json={"name": name})
    set_exam(student, other, 20)
    second = with_plan(student, other)
    total = used(first)
    for day, minutes in used(second).items():
        total[day] = total.get(day, 0) + minutes
    assert max(total.values()) <= 45


def test_today_shows_the_work_of_all_courses(student, ready) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    active = with_plan(student, ready)
    today = student.get("me/today").json()
    expected = [t["id"] for t in active["tasks"] if t["due_on"] <= str(date.today())]
    assert [t["id"] for t in today] == expected and today[0]["course"] == "Software Quality"
    check(student)
    assert any(n["type"] == "tasks_today" for n in notices(student))


def test_the_exam_is_announced(student, ready) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    with_plan(student, ready)
    set_exam(student, ready, 7)
    check(student)
    check(student)
    assert [n["body"] for n in notices(student) if n["type"] == "exam_soon"] == [
        "The exam in Software Quality is in 7 days"
    ]


def test_notifications_can_be_read(student, ready) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    with_plan(student, ready)
    first, *others = notices(student)
    assert first["read_at"] is None and others
    assert student.patch(f"notifications/{first['id']}").status_code == 204
    assert [n["read_at"] is None for n in notices(student)].count(False) == 1
    student.post("me/notifications/read")
    assert all(n["read_at"] for n in notices(student))


def test_the_daily_check_of_one_student_touches_nobody_else(student, new_student, ready) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    active = with_plan(student, ready)
    move_back(student, [active["tasks"][0]["id"]])
    other = new_student()
    tasks.check_plans.delay(other.get("me").json()["id"])
    assert notices(other) == []
    assert not [n for n in notices(student) if n["type"] == "tasks_moved"]


def test_a_task_shows_what_it_needs(student, new_student, ready) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    todo = with_plan(student, ready)["tasks"]
    task = next(t for t in todo if t["topic"] == "Unit testing")
    found = student.get(f"study-tasks/{task['id']}").json()
    assert found["course_id"] == ready and found["task"] == task
    [passage] = found["passages"]
    assert passage["quote"] in passage["text"] and passage["material_name"] == "unit.txt"
    today = [t["id"] for t in todo if t["due_on"] == str(date.today()) and t["id"] != task["id"]]
    assert (found["next"] and found["next"]["id"]) == (today[0] if today else None)
    assert new_student().get(f"study-tasks/{task['id']}").status_code == 404
