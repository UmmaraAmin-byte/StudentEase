"""Decide what a file is from its content. The extension must agree with it."""

import zipfile
from typing import BinaryIO

EXTENSIONS = {
    "pdf": "pdf",
    "docx": "docx",
    "doc": "doc",
    "pptx": "pptx",
    "ppt": "ppt",
    "xlsx": "xlsx",
    "csv": "csv",
    "txt": "txt",
    "png": "png",
    "jpg": "jpeg",
    "jpeg": "jpeg",
    "zip": "zip",
}
CONTENT_TYPES = {
    "pdf": "application/pdf",
    "png": "image/png",
    "jpeg": "image/jpeg",
}
_OFFICE_PARTS = {
    "word/document.xml": "docx",
    "ppt/presentation.xml": "pptx",
    "xl/workbook.xml": "xlsx",
}
_MAX_OFFICE_BYTES = 500 * 1024 * 1024


class BadFile(Exception):
    """The file cannot be accepted. The message is shown to the student."""


def extension(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def detect(name: str, file: BinaryIO) -> str:
    expected = EXTENSIONS.get(extension(name))
    if expected is None:
        raise BadFile("This file type is not supported")
    actual = _sniff(file, expected)
    file.seek(0)
    if actual != expected:
        raise BadFile(f"The content does not match the .{extension(name)} extension")
    return actual


def _sniff(file: BinaryIO, expected: str) -> str | None:
    file.seek(0)
    head = file.read(1024)
    if not head:
        raise BadFile("The file is empty")
    if b"%PDF-" in head:
        return "pdf"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head.startswith(b"PK"):
        return _sniff_zip(file)
    if head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        # Old Office files hold a directory of stream names in UTF-16.
        file.seek(0)
        data = file.read()
        if "WordDocument".encode("utf-16-le") in data:
            return "doc"
        if "PowerPoint Document".encode("utf-16-le") in data:
            return "ppt"
        return None
    if expected in ("txt", "csv"):
        file.seek(0)
        decode_text(file.read())
        return expected
    return None


def _sniff_zip(file: BinaryIO) -> str:
    file.seek(0)
    try:
        with zipfile.ZipFile(file) as archive:
            names = archive.namelist()
            total = sum(i.file_size for i in archive.infolist())
    except (zipfile.BadZipFile, ValueError, NotImplementedError) as error:
        raise BadFile("The file is damaged and cannot be opened") from error
    for part, kind in _OFFICE_PARTS.items():
        if part in names:
            if total > _MAX_OFFICE_BYTES:
                raise BadFile("The file is too large when opened")
            return kind
    return "zip"


def decode_text(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        encodings = ["utf-16"]
    else:
        if b"\0" in data:
            raise BadFile("The file is not plain text")
        encodings = ["utf-8-sig", "cp1252"]
    for encoding in encodings:
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise BadFile("The text encoding is not supported. Save the file as UTF-8.")
