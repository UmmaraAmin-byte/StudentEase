"""Reliability: unusual input and failing parts give a clear answer, and the app goes on after."""

import asyncio
import time
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import redis
from botocore.exceptions import EndpointConnectionError
from celery.beat import Service
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.api.deps import open_db
from app.main import app
from app.platform import storage
from app.services import academics
from app.workers import tasks
from tests.conftest import PASSWORD, Student


@pytest.mark.parametrize("path", ["courses", "semesters"])
def test_a_huge_page_number_is_refused(student: Student, path: str) -> None:
    assert student.get(path, params={"offset": 2**63}).status_code == 422


def test_a_zero_byte_in_a_text_is_refused(student: Student) -> None:
    course = student.new_course()
    semester = student.get("semesters").json()["items"][0]["id"]
    tries = [
        student.post("courses", json={"semester_id": semester, "title": "A\x00B"}),
        student.patch("me", json={"full_name": "A\x00B"}),
        student.get(f"courses/{course}/search", params={"q": "A\x00B"}),
    ]
    assert [r.status_code for r in tries] == [422, 422, 422]
    assert student.get("courses").json()["total"] == 1


def _fails(error: Exception):  # type: ignore[no-untyped-def]
    def call(*_: object, **__: object) -> None:
        raise error

    return call


def _says_try_later(response) -> None:  # type: ignore[no-untyped-def]
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "30"
    error = response.json()["error"]
    assert error["code"] == "try_later" and "psycopg" not in response.text


def test_the_database_is_down_and_comes_back(
    student: Student, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as patch:
        down = OperationalError("SELECT secret", {}, Exception("psycopg: connection refused"))
        patch.setattr(academics, "list_courses", _fails(down))
        response = student.get("courses")
        _says_try_later(response)
        assert "secret" not in response.text
    assert student.get("courses").status_code == 200


def test_redis_is_down_and_comes_back(student: Student, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.platform import rate_limit

    login = {"email": student.email, "password": PASSWORD}
    with monkeypatch.context() as patch:
        patch.setattr(rate_limit, "get_redis", _fails(redis.ConnectionError("refused")))
        # Without the counter nobody could stop a guesser, so a login is refused and not let in.
        _says_try_later(student.post("auth/login", json=login))
        assert student.get("courses").status_code == 200
    assert student.post("auth/login", json=login).status_code == 200


def test_an_upload_leaves_nothing_while_the_storage_is_down(
    student: Student, monkeypatch: pytest.MonkeyPatch
) -> None:
    course = student.new_course()
    files = [("files", ("notes.txt", b"Testing finds defects."))]
    with monkeypatch.context() as patch:
        patch.setattr(storage, "put", _fails(EndpointConnectionError(endpoint_url="http://s3")))
        _says_try_later(student.post(f"courses/{course}/uploads", files=files))
    assert student.get(f"courses/{course}/materials").json()["total"] == 0
    student.upload_one(course, "notes.txt", b"Testing finds defects.")
    assert student.get(f"courses/{course}/materials").json()["items"][0]["status"] == "ready"


def test_an_unknown_error_shows_no_details_and_saves_nothing(student: Student) -> None:
    def broken():  # type: ignore[no-untyped-def]
        raise RuntimeError("password=hunter2")

    app.dependency_overrides[open_db] = broken
    try:
        response = TestClient(app, raise_server_exceptions=False).get("/api/v1/health")
    finally:
        del app.dependency_overrides[open_db]
    assert response.status_code == 500 and "hunter2" not in response.text
    assert response.json()["error"]["request_id"]


def test_the_same_request_sent_twice_changes_things_once(student: Student) -> None:
    """A phone with a bad connection repeats requests."""
    course = student.new_course()
    first = student.upload_one(course, "a.txt", b"Testing finds defects.")
    again = student.upload_one(course, "a.txt", b"Testing finds defects.")
    assert (first["status"], again["status"]) == ("queued", "duplicate")
    assert student.delete(f"courses/{course}").status_code == 204
    assert student.delete(f"courses/{course}").status_code == 404


def test_a_job_that_was_cut_off_starts_again(monkeypatch: pytest.MonkeyPatch) -> None:
    tasks.celery_app.conf.task_always_eager = False
    try:
        jobs = [tasks.delete_files.apply_async(("x/",), queue="celery").id for _ in range(2)]
    finally:
        tasks.celery_app.conf.task_always_eager = True
    with tasks.celery_app.connection_for_read() as dead:
        # A worker takes both jobs and never says that they are done.
        channel: Any = dead.default_channel
        for _ in jobs:
            assert channel.basic_get("celery")
        channel.qos._on_collect.cancel()  # a worker that is killed cannot give them back

        class Workers:
            def active(self) -> dict[str, list[dict[str, str]]]:
                return {"another": [{"id": jobs[0]}]}

            def reserved(self) -> None:
                return None

            scheduled = reserved

        monkeypatch.setattr(tasks.celery_app.control, "inspect", lambda **_: Workers())
        assert tasks.resume_lost_jobs() == 1
        assert tasks.resume_lost_jobs() == 0
        again = channel.basic_get("celery")
        assert again and again.headers["id"] == jobs[1]


def test_a_crowd_does_not_block_the_server(student: Student) -> None:
    """300 requests at the same moment. Without turns they blocked each other for 30 seconds."""
    student.new_course()
    headers = {"Authorization": student.headers["Authorization"]}

    async def crowd() -> list[int]:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            calls = [client.get("/api/v1/me/today", headers=headers) for _ in range(300)]
            return [r.status_code for r in await asyncio.gather(*calls)]

    started = time.monotonic()
    assert set(asyncio.run(crowd())) == {200}
    assert time.monotonic() - started < 20


def test_the_schedule_needs_no_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Its file could not be locked once, and then no scheduled job ran until a restart."""
    monkeypatch.chdir(tmp_path)
    sent: list[str] = []
    chosen = tasks.celery_app.conf.beat_scheduler
    beat = Service(tasks.celery_app, scheduler_cls=chosen)
    monkeypatch.setattr(beat.scheduler, "apply_async", lambda entry, **_: sent.append(entry.task))
    for entry in beat.scheduler.schedule.values():
        entry.last_run_at -= timedelta(hours=2)
    while beat.scheduler.tick() == 0:
        pass
    beat.sync()
    assert sorted(sent) == sorted(e["task"] for e in tasks.celery_app.conf.beat_schedule.values())
    assert list(tmp_path.iterdir()) == []
