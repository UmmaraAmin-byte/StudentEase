import io
import socket
import stat
import threading
import zipfile

import pytest

from app.config import get_settings
from app.ingestion import archives
from app.ingestion.chunking import MAX_CHARS, split_page
from app.ingestion.filetypes import BadFile, detect
from app.ingestion.pages import Block, page_text, parse_text
from app.platform import storage, virus_scan
from tests import files


@pytest.mark.parametrize(
    "name,make,kind",
    [
        ("a.pdf", lambda: files.pdf(("A", "b")), "pdf"),
        ("a.DOCX", files.docx, "docx"),
        ("a.pptx", files.pptx, "pptx"),
        ("a.xlsx", files.xlsx, "xlsx"),
        ("a.png", files.picture, "png"),
        ("a.jpg", lambda: files.picture(kind="JPEG"), "jpeg"),
        ("a.zip", lambda: files.zip_of({"a.txt": b"x"}), "zip"),
        ("a.txt", lambda: "naïve café".encode(), "txt"),
        ("a.csv", lambda: "a,b".encode("utf-16"), "csv"),
    ],
)
def test_accepts_real_files(name, make, kind) -> None:  # type: ignore[no-untyped-def]
    assert detect(name, io.BytesIO(make())) == kind


@pytest.mark.parametrize(
    "name,content,reason",
    [
        ("virus.exe", b"MZ", "not supported"),
        ("noextension", b"text", "not supported"),
        ("fake.pdf", b"just words", "does not match"),
        ("fake.docx", files.zip_of({"a.txt": b"x"}), "does not match"),
        ("fake.png", b"%PDF-1.7", "does not match"),
        ("notes.txt", b"\x89PNG\r\n\x1a\n", "does not match"),
        ("notes.txt", b"MZ\0\0", "not plain text"),
        ("broken.docx", b"PK\x03\x04garbage", "damaged"),
        ("empty.txt", b"", "empty"),
    ],
)
def test_refuses_files_by_content(name: str, content: bytes, reason: str) -> None:
    with pytest.raises(BadFile, match=reason):
        detect(name, io.BytesIO(content))


def names(content: bytes) -> list[tuple[str, str]]:
    return [(folder, name) for folder, name, _ in archives.unpack(io.BytesIO(content))]


def test_unzips_folders_and_skips_system_files() -> None:
    content = files.zip_of(
        {"SQE/Week 1/a.txt": b"x", "__MACOSX/SQE/._a.txt": b"x", "SQE/.DS_Store": b"x"}
    )
    assert names(content) == [("SQE/Week 1", "a.txt")]


@pytest.mark.parametrize(
    "path", ["../evil.txt", "a/../../evil.txt", "/etc/passwd", "C:\\x.txt", "..\\x.txt"]
)
def test_refuses_paths_that_leave_the_folder(path: str) -> None:
    with pytest.raises(BadFile, match="unsafe"):
        names(files.zip_of({"good.txt": b"x", path: b"x"}))


def test_refuses_links_bombs_and_too_many_files(monkeypatch: pytest.MonkeyPatch) -> None:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        link = zipfile.ZipInfo("link.txt")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive.writestr(link, "/etc/passwd")
    with pytest.raises(BadFile, match="link"):
        names(out.getvalue())
    with pytest.raises(BadFile, match="suspicious"):
        names(files.zip_of({"bomb.txt": b"0" * 20_000_000}))
    monkeypatch.setattr(get_settings(), "max_batch_files", 2)
    with pytest.raises(BadFile, match="more than 2"):
        names(files.zip_of({f"{i}.txt": b"x" for i in range(3)}))
    monkeypatch.setattr(get_settings(), "max_batch_bytes", 10)
    with pytest.raises(BadFile, match="too large"):
        names(files.zip_of({"a.txt": b"x" * 11}))


def test_refuses_an_archive_that_lies_about_its_size() -> None:
    content = files.zip_of({"a.txt": bytes(range(256)) * 20})
    lie = content.replace((5120).to_bytes(4, "little"), (10).to_bytes(4, "little"))
    assert lie != content
    with pytest.raises(BadFile):
        names(lie)


def test_passages_keep_their_heading_and_size() -> None:
    blocks = [
        Block(kind="text", text="Carried over."),
        Block(kind="heading", text="Coverage"),
        Block(kind="text", text="Branch coverage counts decisions. " * 100),
        Block(kind="table", text="| A | B |\n| --- | --- |\n" + "| 1 | long cell |\n" * 200),
    ]
    passages, last = split_page(blocks, "Earlier topic")
    assert passages[0].heading == "Earlier topic"
    assert {p.heading for p in passages[1:]} == {"Coverage"} and last == "Coverage"
    assert all(len(p.text) <= MAX_CHARS + 10 for p in passages)
    tables = [p.text for p in passages if "long cell" in p.text]
    assert len(tables) > 1 and all("| A | B |" in t for t in tables)


def test_a_page_with_only_a_title_is_still_found() -> None:
    passages, _ = split_page([Block(kind="heading", text="Mutation testing")], None)
    assert [p.text for p in passages] == ["Mutation testing"]


def test_page_text_can_be_read_back() -> None:
    blocks = [Block(kind="heading", text="T"), Block(kind="text", text="a\nb")]
    assert parse_text(page_text(blocks)) == blocks


@pytest.mark.parametrize("reply,infected", [(b"stream: OK\0", False), (b"stream: X FOUND\0", True)])
def test_asks_the_virus_scanner(monkeypatch, reply: bytes, infected: bool) -> None:  # type: ignore[no-untyped-def]
    """Uses a small stand-in that speaks ClamAV's protocol. It does not run ClamAV itself."""
    ours, theirs = socket.socketpair()
    received = bytearray()

    def answer() -> None:
        while not received.endswith(b"\0\0\0\0"):
            received.extend(theirs.recv(65536))
        theirs.sendall(reply)

    thread = threading.Thread(target=answer)
    thread.start()
    monkeypatch.setattr(get_settings(), "clamav_host", "clamav")
    monkeypatch.setattr(socket, "create_connection", lambda *_, **__: ours)
    assert virus_scan.is_infected(io.BytesIO(b"hello")) is infected
    thread.join()
    theirs.close()
    assert bytes(received) == b"zINSTREAM\0\0\0\0\5hello\0\0\0\0"


def test_a_silent_scanner_means_no() -> None:
    settings = get_settings()
    settings.clamav_host = "127.0.0.1"
    try:
        with pytest.raises(virus_scan.ScanUnavailable):
            virus_scan.is_infected(io.BytesIO(b"hello"))
    finally:
        settings.clamav_host = ""


def test_storage_never_deletes_a_whole_student() -> None:
    for prefix in ("", "user", "user/"):
        with pytest.raises(ValueError):
            storage.delete_prefix(prefix)
