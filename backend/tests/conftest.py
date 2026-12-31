import os
import uuid
from collections.abc import Callable, Iterator

# Set before the app is imported. A separate database keeps development data safe.
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://examready:local@127.0.0.1:5432/examready_test"
)
os.environ["REDIS_URL"] = os.environ.get("TEST_REDIS_URL", "redis://127.0.0.1:6379/1")
os.environ["JWT_SECRET"] = "test-secret-that-is-long-enough-123456"
os.environ["COOKIE_SECURE"] = "true"

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db.session import get_engine
from app.main import app
from app.platform.rate_limit import get_redis

PASSWORD = "correct horse battery"


@pytest.fixture(scope="session", autouse=True)
def _schema() -> None:
    """Builds the schema with the real migrations, down and up again."""
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    command.downgrade(config, "base")
    command.upgrade(config, "head")


@pytest.fixture(autouse=True)
def _clean() -> Iterator[None]:
    yield
    with get_engine().begin() as conn:
        conn.execute(text("TRUNCATE users CASCADE"))
    get_redis().flushdb()


class Student(TestClient):
    """A browser with its own cookies, logged in as one student."""

    def __init__(self, email: str | None = None) -> None:
        super().__init__(app, base_url="https://testserver/api/v1/")
        self.email = email or f"{uuid.uuid4().hex[:8]}@example.com"

    def sign_up(self) -> "Student":
        r = self.post(
            "auth/register",
            json={"email": self.email, "password": PASSWORD, "full_name": "Test Student"},
        )
        assert r.status_code == 201, r.text
        self.use(r.json()["access_token"])
        return self

    def use(self, token: str) -> None:
        self.headers["Authorization"] = f"Bearer {token}"

    def semester(self, **over: object) -> dict:
        body = {"name": "Fall 2026", "starts_on": "2026-09-01", "ends_on": "2027-01-31"} | over
        r = self.post("semesters", json=body)
        assert r.status_code == 201, r.text
        return r.json()

    def course(self, semester_id: str, **over: object) -> dict:
        r = self.post(
            "courses", json={"semester_id": semester_id, "title": "Software Quality"} | over
        )
        assert r.status_code == 201, r.text
        return r.json()


@pytest.fixture
def new_student() -> Callable[[], Student]:
    return lambda: Student().sign_up()


@pytest.fixture
def student(new_student: Callable[[], Student]) -> Student:
    return new_student()


@pytest.fixture
def visitor() -> Student:
    return Student()
