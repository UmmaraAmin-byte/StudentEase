"""What the person who runs the server needs to know. It shows no content of any student."""

import shutil
import time
from datetime import UTC, datetime, timedelta

import httpx
import redis
from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Payment, PaymentStatus, RefreshToken, SampleStudent, User
from app.platform import counters, llm, mail, storage
from app.platform.store import get_redis

HEARTBEAT = "worker:seen"
BACKUP = "backup:last"  # written by infra/backup.sh
QUEUES = ("celery", "files")  # what students wait for, and files to read
MANY_JOBS = 200


def worker_is_alive() -> None:
    get_redis().set(HEARTBEAT, int(time.time()))


def _age(key: str) -> float | None:
    """Seconds since the time that is stored there."""
    value = get_redis().get(key)
    return time.time() - int(value) if value else None  # type: ignore[arg-type]


def waiting_jobs() -> int:
    return sum(int(get_redis().llen(name)) for name in QUEUES)  # type: ignore[arg-type]


def model_name() -> str | None:
    try:
        reply = httpx.get(f"{get_settings().ml_url}/model", timeout=5)
        reply.raise_for_status()
        return str(reply.json()["name"])
    except (httpx.HTTPError, KeyError, ValueError):
        return None


def problems() -> list[str]:
    """In words that say what to do."""
    found = []
    age = _age(HEARTBEAT)
    if age is None or age > 600:
        found.append("The worker is not running. Documents, tests and plans do not move.")
    if waiting_jobs() > MANY_JOBS:
        found.append("Many jobs are waiting. The server is too slow for the number of students.")
    if model_name() is None:
        found.append("The prediction service does not answer. Estimates are not updated.")
    try:
        storage.list_keys("none/")
    except (BotoCoreError, ClientError):
        found.append("The file storage does not answer. Documents cannot be opened or uploaded.")
    disk = shutil.disk_usage("/")
    if disk.free < disk.total / 10:
        found.append("Less than 10% of the disk is free.")
    backup = _age(BACKUP)
    if backup is None:
        found.append("There is no backup yet. Run infra/backup.sh every day.")
    elif backup > 36 * 3600:
        found.append("The last backup is older than 36 hours.")
    today = counters.last_days(1)[0][1]
    if today["ai_failures"] >= 10 and today["ai_failures"] * 2 > today["ai_requests"]:
        found.append("More than half of today's AI requests failed. Check the Gemini key.")
    allowed = get_settings().gemini_requests_per_day
    if allowed and llm.used_today() >= allowed:
        found.append("Today's AI requests are used up for everyone.")
    if today["server_errors"] >= 10:
        found.append("The server had 10 or more errors today. Read its log.")
    return found


def watch() -> None:
    """Runs every two minutes. Writes about each problem at most once a day."""
    worker_is_alive()
    to = get_settings().alert_email
    if not to or not mail.is_configured():
        return
    for problem in problems():
        key = f"told:{problem}"
        if get_redis().set(key, 1, ex=86400, nx=True):
            try:
                mail.send(
                    to, "ExamReady needs you", f"{problem}\n\n{get_settings().public_url}/admin"
                )
            except OSError:
                get_redis().delete(key)
                raise


def overview(db: Session) -> dict[str, object]:
    now = datetime.now(UTC)
    real = User.id.not_in(select(SampleStudent.student_id))

    def count(*conditions: object) -> int:
        # Invented students are counted apart, or every number here would be wrong.
        return db.scalar(select(func.count(User.id)).where(real, *conditions)) or 0  # type: ignore[arg-type]

    settings = get_settings()
    income = select(func.sum(Payment.amount)).where(
        Payment.status == PaymentStatus.paid, Payment.environment == "production"
    )
    active = select(func.count(func.distinct(RefreshToken.user_id))).where(
        RefreshToken.created_at > now - timedelta(days=1),
        RefreshToken.user_id.not_in(select(SampleStudent.student_id)),
    )
    backup = get_redis().get(BACKUP)
    return {
        "problems": problems(),
        "students": count(),
        "samples": db.scalar(select(func.count()).select_from(SampleStudent)) or 0,
        "new_this_week": count(User.created_at > now - timedelta(days=7)),
        "active_today": db.scalar(active) or 0,
        "paying": count(User.paid_until > now),
        "income_pkr": (db.scalar(income) or 0) // 100,
        "ai_used": llm.used_today(),
        "ai_allowed": settings.gemini_requests_per_day,
        "waiting_jobs": waiting_jobs(),
        "last_backup": datetime.fromtimestamp(int(backup), UTC) if backup else None,  # type: ignore[arg-type]
        "model": model_name(),
        "days": [{"day": d, "counts": c} for d, c in counters.last_days(14)],
    }


def health() -> dict[str, str]:
    """For an outside monitor. Says which part is down, and nothing else."""
    try:
        age = _age(HEARTBEAT)
    except redis.RedisError:
        return {"status": "down", "redis": "down"}
    worker = "ok" if age is not None and age < 600 else "down"
    return {"status": "ok", "worker": worker}
