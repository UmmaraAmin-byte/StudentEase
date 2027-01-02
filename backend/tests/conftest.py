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
os.environ["S3_ENDPOINT"] = os.environ.get("TEST_S3_ENDPOINT", "http://127.0.0.1:8333")
os.environ.setdefault("S3_ACCESS_KEY", "local")
os.environ.setdefault("S3_SECRET_KEY", "local-secret")
os.environ["S3_BUCKET"] = "examready-test"
os.environ["GEMINI_API_KEY"] = ""
os.environ["CLAMAV_HOST"] = ""
# The tests replace the clock, so a limit for each minute would stop them by chance.
os.environ["GEMINI_REQUESTS_PER_MINUTE"] = "0"

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db.session import get_engine
from app.main import app
from app.platform.store import get_redis
from app.services import mastery
from app.workers.tasks import celery_app

# Jobs run at once in the test process, through the same code as in a worker.
celery_app.conf.task_always_eager = True

# The kind of each file. Run one kind with, for example, `pytest -m security`.
# A file that is not named here tests several parts together, so it is an integration test.
KINDS = {
    "unit": ("test_planning", "test_file_checks", "test_units"),
    "security": ("test_security", "test_isolation", "test_attacks", "test_auth"),
    "reliability": ("test_robustness",),
}


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        name = item.path.stem
        kind = next((k for k, files in KINDS.items() if name in files), "integration")
        item.add_marker(kind)


PASSWORD = "correct horse battery"
AGREED = {"is_adult": True, "accepts_terms": True}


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
        conn.execute(
            text("TRUNCATE users, model_versions, training_interactions, training_runs CASCADE")
        )
    get_redis().flushdb()


class Predictor:
    """Stands in for the ML service, which has its own tests: the smoothed share of right answers."""

    name = "test-model"

    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.exams: list[dict] = []
        self.down = False

    def __call__(
        self, method: str, path: str, body: dict | None = None, timeout: float = 10
    ) -> dict:
        if self.down:
            raise mastery.PredictionUnavailable("ConnectError")
        if path == "/model":
            return {"name": self.name, "fingerprint": self.name, "metrics": {"brier": 0.2}}
        if path == "/predict/exam":
            self.exams.append(body)
            mark = sum(m["percent"] for m in body["marks"]) / len(body["marks"])
            found = {"mark": mark, "low": mark - 9, "high": mark + 9, "mean_error": 12.3}
            return {"model": "test-exam", **found}
        self.requests.append(body)
        topics = []
        for topic in body["topics"]:
            answers = [a["right"] for a in body["answers"] if a["topic"] == topic]
            p = (sum(answers) + 1) / (len(answers) + 2)
            low, high = max(0, p - 0.1), min(1, p + 0.1)
            topics.append(
                {"topic": topic, "probability": p, "low": low, "high": high,
                 "answers": len(answers)}
            )  # fmt: skip
        return {"model": self.name, "topics": topics}


@pytest.fixture(autouse=True)
def predictor(monkeypatch: pytest.MonkeyPatch) -> Predictor:
    fake = Predictor()
    monkeypatch.setattr(mastery, "call", fake)
    return fake


class Student(TestClient):
    """A browser with its own cookies, logged in as one student."""

    def __init__(self, email: str | None = None) -> None:
        super().__init__(app, base_url="https://testserver/api/v1/")
        self.email = email or f"{uuid.uuid4().hex[:8]}@example.com"

    def sign_up(self) -> "Student":
        r = self.post(
            "auth/register",
            json={"email": self.email, "password": PASSWORD, "full_name": "Test Student", **AGREED},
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

    def new_course(self) -> str:
        return self.course(self.semester()["id"])["id"]

    def upload(self, course_id: str, *files: tuple[str, bytes], **data: object) -> list[dict]:
        r = self.post(
            f"courses/{course_id}/uploads",
            files=[("files", (name, content)) for name, content in files],
            data=data,
        )
        assert r.status_code == 202, r.text
        return r.json()

    def upload_one(self, course_id: str, name: str, content: bytes, **data: object) -> dict:
        return self.upload(course_id, (name, content), **data)[0]["files"][0]


@pytest.fixture
def new_student() -> Callable[[], Student]:
    return lambda: Student().sign_up()


@pytest.fixture
def student(new_student: Callable[[], Student]) -> Student:
    return new_student()


@pytest.fixture
def visitor() -> Student:
    return Student()
