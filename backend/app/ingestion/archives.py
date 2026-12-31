"""Unpack a ZIP without trusting anything it says about itself."""

import stat
import tempfile
import zipfile
from collections.abc import Iterator
from pathlib import PurePosixPath
from typing import BinaryIO, cast

from app.config import get_settings
from app.ingestion.filetypes import BadFile

_JUNK = {"thumbs.db", "desktop.ini", ".ds_store"}


def clean_path(raw: str) -> tuple[str, str]:
    """Return (folder, name), or refuse a path that tries to leave its folder."""
    path = PurePosixPath(raw.replace("\\", "/"))
    parts = [p for p in path.parts if p != "."]
    if not parts or path.is_absolute() or ".." in parts or ":" in parts[0] or "\0" in raw:
        raise BadFile("The archive has an unsafe file path")
    folder = "/".join(parts[:-1])
    if len(folder) > 500 or len(parts[-1]) > 255:
        raise BadFile("A file path in the archive is too long")
    return folder, parts[-1]


def _is_junk(raw: str) -> bool:
    parts = PurePosixPath(raw.replace("\\", "/")).parts
    return "__MACOSX" in parts or (bool(parts) and parts[-1].lower() in _JUNK)


def check(archive: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    """Look at every entry before anything is unpacked."""
    settings = get_settings()
    entries = [i for i in archive.infolist() if not i.is_dir() and not _is_junk(i.filename)]
    if not entries:
        raise BadFile("The archive has no files")
    if len(entries) > settings.max_batch_files:
        raise BadFile(f"The archive has more than {settings.max_batch_files} files")
    for entry in entries:
        clean_path(entry.filename)
        mode = entry.external_attr >> 16
        if mode and stat.S_ISLNK(mode):
            raise BadFile("The archive has a link, which is not allowed")
        if entry.flag_bits & 1:
            raise BadFile("The archive is protected by a password")
        if entry.file_size > settings.max_zip_ratio * max(entry.compress_size, 1024):
            raise BadFile("The archive is compressed in a suspicious way")
    if sum(e.file_size for e in entries) > settings.max_batch_bytes:
        raise BadFile("The archive is too large when unpacked")
    return entries


def unpack(file: BinaryIO) -> Iterator[tuple[str, str, BinaryIO | None]]:
    """Yield (folder, name, content). Content is None when one file is over the size limit."""
    settings = get_settings()
    total = 0
    try:
        with zipfile.ZipFile(file) as archive:
            for entry in check(archive):
                folder, name = clean_path(entry.filename)
                if entry.file_size > settings.max_file_bytes:
                    yield folder, name, None
                    continue
                with archive.open(entry) as source, tempfile.TemporaryFile() as out:
                    size = 0
                    # The stated size may be a lie, so count what really comes out.
                    while part := source.read(1024 * 1024):
                        size += len(part)
                        if size > entry.file_size or total + size > settings.max_batch_bytes:
                            raise BadFile("The archive is larger than it claims")
                        out.write(part)
                    total += size
                    out.seek(0)
                    yield folder, name, cast(BinaryIO, out)
    except (zipfile.BadZipFile, NotImplementedError, EOFError, RuntimeError) as error:
        raise BadFile("The archive is damaged and cannot be opened") from error
