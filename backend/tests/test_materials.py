import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import jwt
import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Chunk, Material, Status
from app.db.session import act_as, get_engine
from app.platform import llm, storage
from app.services import materials
from app.workers import tasks
from tests import files
from tests.conftest import Student


@pytest.fixture
def course(student: Student) -> str:
    return student.new_course()


def page(student: Student, material: dict, number: int = 1) -> dict:
    r = student.get(f"materials/{material['id']}/pages/{number}")
    assert r.status_code == 200, r.text
    return r.json()


def fresh(student: Student, material: dict) -> dict:
    return student.get(f"materials/{material['id']}").json()


def upload(student: Student, course: str, name: str, content: bytes, **data: object) -> dict:
    return fresh(student, student.upload_one(course, name, content, **data))


def find(student: Student, course: str, question: str) -> list[dict]:
    r = student.get(f"courses/{course}/search", params={"q": question})
    assert r.status_code == 200, r.text
    return r.json()["items"]


# --- Reading each kind of file ---------------------------------------------------------


def test_pdf_keeps_pages_headings_and_tables(student: Student, course: str) -> None:
    content = files.pdf(
        ("Test Basics", "A test compares actual and expected results. " * 5),
        ("Coverage", "Branch coverage counts decisions. " * 5),
        table=[["Level", "Goal"], ["Unit", "One part"]],
    )
    m = upload(student, course, "lecture 1.pdf", content)
    assert (m["status"], m["page_count"], m["category"]) == ("ready", 2, "lecture")
    second = page(student, m, 2)
    assert second["label"] == "Page 2" and second["method"] == "text"
    assert second["text"].startswith("## Coverage")
    assert "| Level | Goal |" in second["text"] and "| Unit | One part |" in second["text"]
    assert second["text"].count("One part") == 1
    image = student.get(f"https://testserver{second['image_url']}")
    assert image.content.startswith(b"\xff\xd8\xff")


@pytest.mark.parametrize("kind", ["docx", "doc"])
def test_word_files(student: Student, course: str, kind: str) -> None:
    content = files.docx()
    if kind == "doc":
        content = files.old_office(content, "docx", "doc")
    m = upload(student, course, f"notes.{kind}", content)
    assert m["status"] == "ready", m["error"]
    words = page(student, m)["text"]
    assert "## Verification" in words and "## Validation" in words


@pytest.mark.parametrize("kind", ["pptx", "ppt"])
def test_slides(student: Student, course: str, kind: str) -> None:
    content = files.pptx()
    if kind == "ppt":
        content = files.old_office(content, "pptx", "ppt")
    m = upload(student, course, f"week 2.{kind}", content)
    assert (m["status"], m["page_count"]) == ("ready", 2), m["error"]
    first = page(student, m)
    assert first["label"] == "Slide 1" and "## Test levels" in first["text"]
    if kind == "pptx":
        assert "Speaker notes: Ask about unit tests" in first["text"]


def test_sheets_and_text(student: Student, course: str) -> None:
    m = upload(student, course, "marks.xlsx", files.xlsx())
    assert m["page_count"] == 2
    second = page(student, m, 2)
    assert second["label"] == "Marks, rows 52 to 61"
    assert second["text"].startswith("| Topic | Weight |") and "| Topic 59 | 59 |" in second["text"]
    m = upload(student, course, "a.csv", b"name,mark\nx|y,5\n")
    assert "| x\\|y | 5 |" in page(student, m)["text"]
    m = upload(student, course, "a.txt", "First\n\nSecond café".encode())
    assert page(student, m)["text"] == "First\n\nSecond café"


@pytest.mark.parametrize("name", ["photo.png", "photo.jpg", "scan.pdf"])
def test_pictures_and_scans_use_ocr(student: Student, course: str, name: str) -> None:
    make = {
        "png": files.picture,
        "jpg": lambda: files.picture(kind="JPEG"),
        "pdf": files.scanned_pdf,
    }
    m = upload(student, course, name, make[name[-3:]]())
    assert m["status"] == "ready", m["error"]
    read = page(student, m)
    assert read["method"] == "ocr" and read["confidence"] > 0.9
    assert "Regression testing checks" in read["text"]
    assert find(student, course, "regression testing")[0]["material_id"] == m["id"]


@pytest.mark.parametrize(
    "name,content,reason",
    [
        ("locked.pdf", files.pdf(("A", "b"), lock="secret"), "protected by a password"),
        ("broken.pdf", b"%PDF-1.7 nothing here", "damaged"),
        ("broken.png", b"\x89PNG\r\n\x1a\nnothing", "damaged"),
        ("blank.csv", b"\n\n", "no content"),
        ("fake.pdf", b"words", "does not match"),
    ],
)
def test_bad_files_say_why(
    student: Student, course: str, name: str, content: bytes, reason: str
) -> None:
    m = upload(student, course, name, content)
    assert m["status"] == "rejected" and reason in m["error"]


# --- Uploading -------------------------------------------------------------------------


def test_zip_keeps_folders_and_reports_each_file(student: Student, course: str) -> None:
    content = files.zip_of(
        {
            "SQE/Lectures/Lecture 1.txt": b"Unit testing",
            "SQE/Assignments/a1.txt": b"Do this",
            "SQE/tool.exe": b"MZ",
            "SQE/copy.txt": b"Unit testing",
        }
    )
    batch = student.upload(course, ("SQE.zip", content))[0]
    batch = student.get(f"uploads/{batch['id']}").json()
    assert batch["status"] == "ready"
    found = {(f["folder"], f["name"]): (f["status"], f["category"]) for f in batch["files"]}
    assert found == {
        ("SQE", "tool.exe"): ("rejected", "other"),
        ("SQE", "copy.txt"): ("duplicate", "other"),
        ("SQE/Lectures", "Lecture 1.txt"): ("ready", "lecture"),
        ("SQE/Assignments", "a1.txt"): ("ready", "assignment"),
    }
    assert not any("/zip-" in key for key in storage.list_keys(f"{user_id(student)}/{course}/"))


def test_a_bad_zip_leaves_nothing_behind(student: Student, course: str) -> None:
    content = files.zip_of({"good.txt": b"x", "../evil.txt": b"x"})
    batch = student.upload(course, ("bad.zip", content))[0]
    batch = student.get(f"uploads/{batch['id']}").json()
    assert batch["status"] == "rejected" and "unsafe" in batch["error"] and batch["files"] == []
    listed = student.get(f"courses/{course}/materials").json()
    assert [a["name"] for a in listed["archives"]] == ["bad.zip"] and listed["total"] == 0
    assert storage.list_keys(f"{user_id(student)}/{course}/") == []


def test_folder_upload_and_chosen_category(student: Student, course: str) -> None:
    r = student.upload(
        course,
        ("a.txt", b"one"),
        ("b.txt", b"two"),
        paths=["X/a.txt", "X/Y/b.txt"],
        category="textbook",
    )
    assert [(f["folder"], f["category"]) for f in r[0]["files"]] == [
        ("X", "textbook"),
        ("X/Y", "textbook"),
    ]


def test_limits(student: Student, course: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "max_file_bytes", 1024 * 1024)
    m = upload(student, course, "big.txt", b"x" * (1024 * 1024 + 1))
    assert (m["status"], m["error"]) == ("rejected", "The file is larger than 1 MB")
    monkeypatch.setattr(get_settings(), "max_batch_files", 1)
    r = student.post(f"courses/{course}/uploads", files=[("files", ("a.txt", b"x"))] * 2)
    assert r.status_code == 413


def test_large_or_anonymous_uploads_stop_before_the_files_are_read(
    student: Student, visitor: Student, course: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The body is not a valid form, so an answer other than 422 means it was never parsed.
    kind = {"Content-Type": "multipart/form-data; boundary=x"}
    path = f"courses/{course}/uploads"
    assert visitor.post(path, content=b"junk", headers=kind).status_code == 401
    monkeypatch.setattr(get_settings(), "max_batch_bytes", -5_000_000)
    assert student.post(path, content=b"junk", headers=kind).status_code == 413


def test_same_file_in_another_course_is_not_a_duplicate(student: Student, course: str) -> None:
    other = student.course(student.semester(name="Spring")["id"])["id"]
    assert upload(student, course, "a.txt", b"same")["status"] == "ready"
    assert upload(student, other, "a.txt", b"same")["status"] == "ready"
    assert upload(student, course, "b.txt", b"same")["status"] == "duplicate"


def test_an_unreachable_queue_is_reported(student: Student, course: str, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    def refuse(*_: object) -> None:
        raise tasks.QueueError("down")

    with monkeypatch.context() as patch:
        patch.setattr(tasks.process_material, "delay", refuse)
        m = upload(student, course, "a.txt", b"hello there")
    assert m["status"] == "failed"
    assert student.post(f"materials/{m['id']}/retry").status_code == 202
    assert fresh(student, m)["status"] == "ready"
    assert student.post(f"materials/{m['id']}/retry").status_code == 409


# --- Changing the library --------------------------------------------------------------


def user_id(student: Student) -> str:
    return student.get("me").json()["id"]


def test_replace_swaps_file_pages_and_passages(student: Student, course: str) -> None:
    m = upload(student, course, "a.txt", b"Old words about gardening")
    copy = upload(student, course, "copy.txt", b"Old words about gardening")
    r = student.put(f"materials/{m['id']}/file", files={"file": ("b.txt", b"New words on testing")})
    assert r.status_code == 202
    now = fresh(student, m)
    assert (now["name"], now["status"], now["page_count"]) == ("b.txt", "ready", 1)
    assert [h["text"] for h in find(student, course, "words")] == ["New words on testing"]
    assert len(storage.list_keys(f"{user_id(student)}/{course}/{m['id']}/")) == 1
    assert fresh(student, copy)["status"] == "rejected"
    r = student.put(f"materials/{m['id']}/file", files={"file": ("c.pdf", b"not a pdf")})
    assert r.status_code == 422 and fresh(student, m)["name"] == "b.txt"


def test_a_late_job_for_a_replaced_file_changes_nothing(student: Student, course: str) -> None:
    m = upload(student, course, "a.txt", b"Current words")
    tasks.process_material(user_id(student), m["id"], str(uuid.uuid4()))
    assert fresh(student, m)["status"] == "ready"


@pytest.mark.parametrize("what", ["material", "course", "semester"])
def test_delete_removes_files_and_passages(student: Student, what: str) -> None:
    semester = student.semester()["id"]
    course = student.course(semester)["id"]
    m = upload(student, course, "a.pdf", files.pdf(("A", "Words")))
    prefix = f"{user_id(student)}/{course}/"
    assert storage.list_keys(prefix)
    path = {"material": f"materials/{m['id']}", "course": f"courses/{course}"}
    r = student.delete(path.get(what, f"semesters/{semester}"))
    assert r.status_code == 204
    assert storage.list_keys(prefix) == []
    with Session(get_engine()) as db:
        act_as(db, uuid.UUID(user_id(student)))
        assert db.scalars(select(Chunk)).all() == []


def test_change_category(student: Student, course: str) -> None:
    m = upload(student, course, "a.txt", b"x")
    student.patch(f"materials/{m['id']}", json={"category": "syllabus"})
    listed = student.get(f"courses/{course}/materials").json()
    assert listed["total"] == 1 and listed["items"][0]["category"] == "syllabus"


# --- File links ------------------------------------------------------------------------


def test_file_links_expire_and_cannot_be_forged(
    student: Student, visitor: Student, course: str
) -> None:
    m = upload(student, course, "my notes.txt", b"hello")
    url = student.post(f"materials/{m['id']}/link").json()["url"]
    r = visitor.get(f"https://testserver{url}")
    assert r.content == b"hello"
    assert r.headers["content-disposition"] == "attachment; filename*=UTF-8''my%20notes.txt"
    assert r.headers["x-content-type-options"] == "nosniff"
    secret = get_settings().jwt_secret.get_secret_value()
    token = url.rsplit("/", 1)[1]
    claims = jwt.decode(token, secret, algorithms=["HS256"], audience="file")
    claims["exp"] = datetime.now(UTC) - timedelta(seconds=1)
    login = student.headers["Authorization"].split()[1]
    for bad in (jwt.encode(claims, secret), jwt.encode(claims | {"exp": 9e9}, "x" * 32), login):
        assert visitor.get(f"files/{bad}").status_code == 404
    assert visitor.get("me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


# --- Search ----------------------------------------------------------------------------


def test_search_by_meaning_by_words_and_inside_one_course(student: Student, course: str) -> None:
    pages = [
        ("Regression", "Running old tests again after a change finds features that broke. " * 3),
        ("Photosynthesis", "Plants turn sunlight into sugar inside chloroplasts. " * 3),
        ("Standard", "The document IEEE-829 describes test documentation. " * 3),
    ]
    m = upload(student, course, "a.pdf", files.pdf(*pages))
    top = find(student, course, "how do green leaves make energy")[0]
    assert (top["page_no"], top["heading"], top["material_id"]) == (2, "Photosynthesis", m["id"])
    assert find(student, course, "IEEE-829")[0]["page_label"] == "Page 3"
    assert find(student, course, "the of")  # only very common words
    other = student.course(student.semester(name="Spring")["id"])["id"]
    assert find(student, other, "regression") == []


# --- Checking and handwriting ----------------------------------------------------------


def allow(student: Student, yes: bool = True) -> None:
    body = {"handwriting_llm": yes, "model_training": False, "course_llm": False}
    saved = student.put("me/consents", json=body).json()
    assert saved["handwriting_llm"] is yes and saved["model_training"] is False


@pytest.fixture
def gemini(monkeypatch: pytest.MonkeyPatch) -> list[httpx.Request]:
    """Stands in for Google's service. No test here shows how well Gemini really reads."""
    from pydantic import SecretStr

    sent: list[httpx.Request] = []
    answer = (
        '{"lines":[{"text":"Mitosis has $4$ phases","sure":true},{"text":"anafase?","sure":false}]}'
    )

    def reply(url: str, **kwargs: object) -> httpx.Response:
        request = httpx.Request("POST", url, headers=kwargs["headers"], json=kwargs["json"])  # type: ignore[arg-type]
        sent.append(request)
        body = {"candidates": [{"content": {"parts": [{"text": answer}]}}]}
        return httpx.Response(200, json=body, request=request)

    monkeypatch.setattr(get_settings(), "gemini_api_key", SecretStr("test-key"))
    monkeypatch.setattr(llm.httpx, "post", reply)
    return sent


def test_consents_are_off_until_given_and_can_be_withdrawn(student: Student) -> None:
    off = {
        "handwriting_llm": False,
        "model_training": False,
        "course_llm": False,
        "ai_available": False,
        "free_key": True,
    }
    assert student.get("me/consents").json() == off
    allow(student)
    allow(student)
    allow(student, False)
    allow(student)
    with Session(get_engine()) as db:
        act_as(db, uuid.UUID(user_id(student)))
        rows = db.scalar(text("SELECT count(*) FROM consents"))
    assert rows == 2


def test_handwriting_is_never_sent_without_consent(student: Student, course: str, gemini) -> None:  # type: ignore[no-untyped-def]
    m = upload(student, course, "n.png", files.picture(), category="handwritten")
    read = page(student, m)
    assert gemini == [] and read["method"] == "ocr"
    assert m["review_pages"] == [1] and "Allow handwriting reading" in read["note"]
    # After consent the same file can be read again.
    allow(student)
    assert student.post(f"materials/{m['id']}/retry").status_code == 202
    read = page(student, m)
    assert read["method"] == "handwriting" and read["text"] == "Mitosis has $4$ phases\nanafase?"
    assert read["unsure"] == ["anafase?"] and read["confidence"] == 0.5 and read["needs_review"]
    assert len(gemini) == 1 and "test-key" not in str(gemini[0].url)


def test_printed_pages_are_not_sent(student: Student, course: str, gemini) -> None:  # type: ignore[no-untyped-def]
    allow(student)
    upload(student, course, "printed.png", files.picture())
    assert gemini == []


def test_daily_limit_and_failure_keep_the_basic_text(
    student: Student, course: str, gemini, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    allow(student)
    monkeypatch.setattr(get_settings(), "handwriting_pages_per_day", 0)
    m = upload(student, course, "n.png", files.picture(), category="handwritten")
    assert gemini == [] and "daily limit" in page(student, m)["note"]
    monkeypatch.setattr(get_settings(), "handwriting_pages_per_day", 10)

    def down(url: str, **_: object) -> httpx.Response:
        return httpx.Response(503, request=httpx.Request("POST", url))

    monkeypatch.setattr(llm.httpx, "post", down)
    student.post(f"materials/{m['id']}/retry")
    read = page(student, m)
    assert "did not respond" in read["note"] and "Regression testing" in read["text"]


def test_correcting_a_page_updates_search_and_survives_rereading(
    student: Student, course: str, gemini
) -> None:  # type: ignore[no-untyped-def]
    allow(student)
    m = upload(student, course, "n.png", files.picture(), category="handwritten")
    fixed = "## Cell division\n\nThe third phase is anaphase."
    r = student.patch(f"materials/{m['id']}/pages/1", json={"text": fixed})
    assert r.json()["method"] == "corrected" and not r.json()["needs_review"]
    hits = find(student, course, "anaphase")
    assert [(h["heading"], h["text"]) for h in hits] == [
        ("Cell division", "The third phase is anaphase.")
    ]
    assert fresh(student, m)["review_pages"] == []
    with Session(get_engine()) as db:
        act_as(db, uuid.UUID(user_id(student)))
        db.execute(text("UPDATE course_materials SET status = 'failed'"))
        db.commit()
    student.post(f"materials/{m['id']}/retry")
    assert page(student, m)["text"] == fixed


def test_confirming_a_page_keeps_its_text(student: Student, course: str, gemini) -> None:  # type: ignore[no-untyped-def]
    allow(student)
    m = upload(student, course, "n.png", files.picture(), category="handwritten")
    r = student.patch(f"materials/{m['id']}/pages/1", json={}).json()
    assert (r["method"], r["needs_review"], r["unsure"]) == ("handwriting", False, [])


def test_a_temporary_failure_is_tried_again(student: Student, course: str, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    real, calls = storage.download, []

    def flaky(key: str, path: str) -> None:
        calls.append(key)
        if len(calls) < 3:
            raise storage.ClientError({"Error": {"Code": "500"}}, "GetObject")
        real(key, path)

    monkeypatch.setattr(storage, "download", flaky)
    m = upload(student, course, "a.txt", b"hello")
    assert m["status"] == "ready" and len(calls) == 3


def test_the_file_reader_has_no_secrets_and_a_time_limit(
    student: Student, course: str, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    seen: dict = {}
    real = tasks.subprocess.Popen

    def spy(*args: object, **kwargs: object):  # type: ignore[no-untyped-def]
        seen.update(kwargs["env"])  # type: ignore[call-overload]
        return real(*args, **kwargs)  # type: ignore[call-overload]

    monkeypatch.setattr(tasks.subprocess, "Popen", spy)
    monkeypatch.setattr(get_settings(), "extract_timeout", 0.01)
    m = upload(student, course, "a.txt", b"hello")
    assert set(seen) == {"PATH", "HOME", "LANG"}
    assert m["status"] == "rejected" and "too long" in m["error"]


def test_a_file_does_not_hang_when_the_worker_dies(student: Student, course: str) -> None:
    sent = student.upload_one(course, "a.txt", b"Some words about testing.")
    me = student.get("me").json()["id"]
    for minutes, expected in ((29, "processing"), (31, "failed")):
        with Session(get_engine()) as db:
            act_as(db, uuid.UUID(me))
            row = db.get(Material, uuid.UUID(sent["id"]))
            assert row
            row.status = Status.processing
            row.status_at = datetime.now(UTC) - timedelta(minutes=minutes)
            db.commit()
        tasks.end_stuck_files.delay()
        assert fresh(student, sent)["status"] == expected
    assert student.post(f"materials/{sent['id']}/retry").status_code in (200, 202)
    assert fresh(student, sent)["status"] == "ready"


def test_reading_files_does_not_hold_up_other_jobs() -> None:
    router = tasks.celery_app.amqp.router
    queues = {
        name: router.route({}, f"app.workers.tasks.{name}")["queue"].name
        for name in ("process_material", "build_map", "prepare_assessment", "run_agents")
    }
    assert queues.pop("process_material") == "files"
    assert set(queues.values()) == {"celery"}
    # A worker that is started without a choice serves both.
    assert set(tasks.celery_app.amqp.queues) == {"celery", "files"}


def test_the_student_sees_how_far_the_reading_is(
    student: Student, course: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(tasks.process_material, "delay", lambda *_: None)
    sent = student.upload_one(course, "a.txt", b"Paging moves pages.")
    url = f"courses/{course}/materials"
    assert student.get(url).json()["unread"] == 1
    with Session(get_engine()) as db:
        act_as(db, uuid.UUID(student.get("me").json()["id"]))
        row = db.get(Material, uuid.UUID(sent["id"]))
        assert row
        row.status = Status.processing
        db.commit()
    assert student.get(url).json()["items"][0]["pages_read"] is None
    (tmp_path / "progress").write_text("3/12")
    materials.tell_progress(uuid.UUID(sent["id"]), tmp_path / "progress")
    item = student.get(url).json()["items"][0]
    assert (item["pages_read"], item["pages_total"]) == (3, 12)
