"""All stored files as one TAR stream. infra/backup.sh and infra/restore.sh use it.

python -m app.files_backup save > files.tar
python -m app.files_backup load < files.tar
"""

import sys
import tarfile
import tempfile
from typing import IO

from app.platform import storage

IN_MEMORY = 8 * 1024 * 1024


def save(target: IO[bytes]) -> int:
    keys = storage.list_keys("")
    with tarfile.open(fileobj=target, mode="w|") as tar:
        for key in keys:
            with tempfile.SpooledTemporaryFile(IN_MEMORY) as copy:
                for part in storage.open_stream(key).iter_chunks(256 * 1024):
                    copy.write(part)
                entry = tarfile.TarInfo(key)
                entry.size = copy.tell()
                copy.seek(0)
                tar.addfile(entry, copy)
    return len(keys)


def load(source: IO[bytes]) -> int:
    """Put every file back under its old name. Nothing is written to the disk by that name."""
    count = 0
    with tarfile.open(fileobj=source, mode="r|") as tar:
        for entry in tar:
            body = tar.extractfile(entry)
            if body is None:
                continue
            with tempfile.SpooledTemporaryFile(IN_MEMORY) as copy:
                while part := body.read(256 * 1024):
                    copy.write(part)
                copy.seek(0)
                storage.put(entry.name, copy)  # type: ignore[arg-type]
            count += 1
    return count


if __name__ == "__main__":
    if sys.argv[1:] == ["save"]:
        print(f"{save(sys.stdout.buffer)} files saved", file=sys.stderr)
    elif sys.argv[1:] == ["load"]:
        print(f"{load(sys.stdin.buffer)} files put back", file=sys.stderr)
    else:
        sys.exit(__doc__)
