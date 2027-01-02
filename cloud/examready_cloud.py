"""Runs all parts of ExamReady inside one Streamlit app.

Streamlit gives one process, one port and about 2.7 GB of memory. The website and the API answer
on that port, next to Streamlit's own page. Redis, the workers and the prediction service run
beside it. The database and the files are at Neon, because this computer forgets everything when
it restarts.
"""

import asyncio
import logging
import os
import smtplib
import subprocess
import sys
import threading
import time
import urllib.request
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from starlette.middleware.gzip import GZipMiddleware
from starlette.responses import FileResponse, JSONResponse, RedirectResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "cloud" / "site"
log = logging.getLogger("examready.cloud")

# The secrets in Streamlit's settings come on top of these.
DEFAULTS = {
    "PATH_PREFIX": "/~/+",
    "REDIS_URL": "redis://127.0.0.1:6379/0",
    "ML_URL": "http://127.0.0.1:8100",
    "MODELS_DIR": str(ROOT / "backend" / "models"),
    "COOKIE_SECURE": "true",
    # Visitors share the address of Streamlit's own proxy, so this counts all of them together.
    "REGISTER_ATTEMPTS_PER_WINDOW": "60",
    # Neon's free plan has 100 hours of computing a month, and the database sleeps in between.
    "HOUSEKEEPING_SECONDS": "1800",
    "EXTRACT_MEMORY_MB": "4096",
    "OMP_NUM_THREADS": "2",
    "MALLOC_ARENA_MAX": "2",
    # Invented students beside the demo student. Only missing ones are added at a start.
    "SAMPLE_STUDENTS": "500",
}
# The same rules as in frontend/nginx.conf, but Streamlit's page on this address may show the site.
HEADERS = {
    "Strict-Transport-Security": "max-age=31536000",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "SAMEORIGIN",
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "font-src 'self' data:; frame-ancestors 'self'; base-uri 'self'; form-action 'self'"
    ),
}
# Streamlit's proxy answers 500 in place of many errors (401, 403 and 422, for example), drops most
# headers, and passes on only the cookies it knows. So an error travels as 404 with its real status
# in the content type, and the login travels in a header and a cookie that Streamlit itself uses.
# frontend/src/lib/api.ts does the other half.
PASSED_ON = {200, 201, 202, 204, 206, 304, 307, 400, 404, 405, 409}
COOKIE, KNOWN_COOKIE = b"examready_refresh=", b"_streamlit_session="
CELERY = [sys.executable, "-m", "celery", "-A", "app.workers.tasks", "worker", "--loglevel=INFO"]
SERVICES = {
    "redis": (ROOT, ["redis-server", "--bind", "127.0.0.1", "--save", "", "--maxmemory", "100mb"]),
    "predictions": (
        ROOT / "ml",
        [sys.executable, "-m", "uvicorn", "service.app:app", "--port", "8100"],
    ),
    # These jobs mostly wait for the database and the AI, so threads are enough.
    "worker": (
        ROOT / "backend",
        [
            *CELERY,
            "--queues=celery",
            "--pool=threads",
            "--concurrency=3",
            "--beat",
            "-n",
            "jobs@%h",
        ],
    ),
    # One file at a time, as in docker-compose.yml.
    "reader": (ROOT / "backend", [*CELERY, "--queues=files", "--pool=solo", "-n", "files@%h"]),
}

_api: ASGIApp | None = None
_stop = threading.Event()


def _settings() -> None:
    import streamlit as st

    for name, value in DEFAULTS.items():
        os.environ.setdefault(name, value)
    for name, value in st.secrets.to_dict().items():
        if not isinstance(value, dict):
            os.environ[name] = str(value)
    # With a Gmail account, its address and an app password are enough.
    user = os.environ.get("SMTP_USER", "").strip()
    if user:
        os.environ.setdefault("MAIL_FROM", f"ExamReady <{user}>")
    if user.endswith("@gmail.com"):
        os.environ.setdefault("SMTP_HOST", "smtp.gmail.com")
        # Google shows the app password in four groups, which are easy to copy with their spaces.
        os.environ["SMTP_PASSWORD"] = "".join(os.environ.get("SMTP_PASSWORD", "").split())


def _wait_for(url: str) -> None:
    for _ in range(120):
        try:
            with urllib.request.urlopen(url, timeout=5):  # noqa: S310
                return
        except OSError:
            time.sleep(1)
    raise TimeoutError(url)


def _run(*arguments: str) -> None:
    subprocess.run([sys.executable, *arguments], cwd=ROOT / "backend", check=True)  # noqa: S603


def _check_mail() -> None:
    """Turns email off if the account does not work.

    Otherwise every new student would wait for an email that never comes, and could not go on.
    """
    from app.config import get_settings
    from app.platform import mail

    if not mail.is_configured():
        log.warning("Email: off, because SMTP_USER and SMTP_PASSWORD are not set")
        return
    for _ in range(2):  # a server that does not answer takes 20 seconds each time
        try:
            mail.check()
            log.warning("Email: the account works")
            return
        except smtplib.SMTPAuthenticationError:
            reason = "the address or the app password is wrong"
            break
        except Exception as problem:
            # Only the kind of problem, because its text can hold the password.
            reason = type(problem).__name__
            time.sleep(3)
    log.warning("Email: off, because the account does not work: %s", reason)
    os.environ["SMTP_HOST"] = ""  # the workers start later and read this too
    get_settings.cache_clear()


def _prepare() -> ASGIApp:
    _settings()
    _run("fetch_models.py")
    _run("-m", "alembic", "upgrade", "head")
    backend = str(ROOT / "backend")
    if backend not in sys.path:
        sys.path.insert(0, backend)
    _check_mail()
    from app.main import app

    return app


def _load_demo() -> None:
    """Adds the sample student once. DEMO_COMMAND = "reset" makes a new one at the next start."""
    password = os.environ.get("DEMO_PASSWORD")
    if not password:
        return
    _wait_for(f"{os.environ['ML_URL']}/model")
    command = os.environ.get("DEMO_COMMAND", "load")
    # It says so and ends if the student is already there.
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "app.demo", command, "--password", password],
        cwd=ROOT / "backend",
        stdout=subprocess.DEVNULL,  # it would print the password into the log
        stderr=subprocess.PIPE,
        text=True,
    )
    log.warning("Sample student: %s", done.stderr.strip()[-500:] or "ready")


def _load_students() -> None:
    """Fills the app with invented students. SAMPLE_STUDENTS = "0" in the secrets deletes them."""
    password = os.environ.get("DEMO_PASSWORD")
    if not password:
        return
    count = os.environ["SAMPLE_STUDENTS"]
    command = ["load", "--count", count, "--password", password] if int(count) else ["remove"]
    # Visitors go first, because this takes some minutes.
    done = subprocess.run(  # noqa: S603
        ["nice", sys.executable, "-W", "ignore", "-m", "app.demo.students", *command],  # noqa: S607
        cwd=ROOT / "backend",
        capture_output=True,
        text=True,
    )
    last = (done.stdout if done.returncode == 0 else done.stderr).strip()[-500:]
    log.warning("Sample students: %s", last)


def _check_ai() -> None:
    """Writes into the log whether Gemini accepts the key. This uses none of the daily requests."""
    from app.config import get_settings

    settings = get_settings()
    key = settings.gemini_api_key.get_secret_value()
    if not key:
        log.warning("AI: off, because GEMINI_API_KEY is not set")
        return
    request = urllib.request.Request(  # noqa: S310
        f"{settings.gemini_url}/models/{settings.gemini_model}", headers={"x-goog-api-key": key}
    )
    try:
        with urllib.request.urlopen(request, timeout=20):  # noqa: S310
            log.warning("AI: Gemini accepts the key for %s", settings.gemini_model)
    except Exception as problem:
        # Only the status or the kind of problem, because its text can hold the key.
        reason = getattr(problem, "code", type(problem).__name__)
        log.warning("AI: Gemini did not accept the key: %s", reason)


def _after_start() -> None:
    _check_ai()
    _load_demo()
    _load_students()


def _supervise() -> None:
    """Starts everything, and starts a part again when it ends."""
    global _api
    running: dict[str, subprocess.Popen[bytes]] = {}
    started = time.monotonic()
    while not _stop.is_set():
        try:
            _api = _api or _prepare()
            break
        except Exception:  # for example, when Neon does not answer yet
            log.exception("ExamReady could not start. Trying again")
            _stop.wait(15)
    demo = threading.Thread(target=_after_start, daemon=True)
    while not _stop.is_set():
        for name, (folder, command) in SERVICES.items():
            process = running.get(name)
            if process is None or process.poll() is not None:
                if process is not None:
                    log.warning("%s ended with %s and starts again", name, process.returncode)
                running[name] = subprocess.Popen(command, cwd=folder)  # noqa: S603
        if demo.ident is None:
            log.warning("ExamReady is open after %.0f seconds", time.monotonic() - started)
            demo.start()
        _stop.wait(5)
    for process in running.values():
        process.terminate()


@asynccontextmanager
async def lifespan(_: object) -> AsyncIterator[dict[str, object]]:
    _stop.clear()
    thread = threading.Thread(target=_supervise, daemon=True)
    thread.start()
    yield {}
    _stop.set()
    await asyncio.to_thread(thread.join, 10)


async def _site(scope: Scope, receive: Receive, send: Send) -> None:
    path = scope["path"].removeprefix("/app").lstrip("/")
    file = (SITE / path).resolve()
    if not path or not file.is_file() or not file.is_relative_to(SITE):
        file = SITE / "index.html"  # a page inside the website
    lasting = file.parent.name == "assets"
    headers = {"Cache-Control": "public, max-age=31536000, immutable" if lasting else "no-cache"}
    await FileResponse(file, headers=headers)(scope, receive, send)


async def _answer(scope: Scope, receive: Receive, send: Send) -> None:
    if scope["path"] == "/app":
        prefix = os.environ.get("PATH_PREFIX", DEFAULTS["PATH_PREFIX"])
        await RedirectResponse(f"{prefix}/app/")(scope, receive, send)
    elif scope["path"].startswith("/app/"):
        await _site(scope, receive, send)
    elif _api is None:
        problem = {"code": "starting", "message": "ExamReady is starting. Try again in a minute."}
        await JSONResponse({"error": problem}, 503)(scope, receive, send)
    else:
        await _api(scope, receive, send)


_zipped = GZipMiddleware(_answer, minimum_size=1000)


def _for_proxy(message: Message) -> None:
    status: int = message["status"]
    headers = []
    for name, value in message.get("headers", []):
        if name == b"content-type" and status >= 400:
            value += b"; status=%d" % status
        elif name == b"set-cookie" and value.startswith(COOKIE):
            value = KNOWN_COOKIE + value.removeprefix(COOKIE)
        headers.append((name, value))
    if status not in PASSED_ON:
        message["status"] = 404
    message["headers"] = headers


def _from_proxy(headers: list[tuple[bytes, bytes]]) -> list[tuple[bytes, bytes]]:
    changed = []
    for name, value in headers:
        if name == b"cookie":
            value = value.replace(KNOWN_COOKIE, COOKIE)
        elif name == b"x-xsrftoken":
            name = b"authorization"
        changed.append((name, value))
    return changed


class Website:
    """Answers /app and /api. Everything else belongs to Streamlit."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        if scope["type"] != "http" or not (path == "/app" or path.startswith(("/app/", "/api/"))):
            await self.app(scope, receive, send)
            return

        async def with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                _for_proxy(message)
                mine = [(k.lower().encode(), v.encode()) for k, v in HEADERS.items()]
                message["headers"] = [*message.get("headers", []), *mine]
            await send(message)

        scope = {**scope, "headers": _from_proxy(scope["headers"])}
        # A student's file is passed on as it is.
        answer = _answer if path.startswith("/api/v1/files/") else _zipped
        await answer(scope, receive, with_headers)
