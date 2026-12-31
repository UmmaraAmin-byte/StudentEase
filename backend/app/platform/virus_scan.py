import socket
import struct
from typing import BinaryIO

from app.config import get_settings


class ScanUnavailable(Exception):
    pass


def is_infected(file: BinaryIO) -> bool:
    """Ask ClamAV about a file. If a scanner is set up but silent, the file is not accepted."""
    host = get_settings().clamav_host
    if not host:
        return False
    file.seek(0)
    try:
        with socket.create_connection((host, 3310), timeout=60) as sock:
            sock.sendall(b"zINSTREAM\0")
            while part := file.read(64 * 1024):
                sock.sendall(struct.pack("!I", len(part)) + part)
            sock.sendall(struct.pack("!I", 0))
            answer = b""
            while not answer.endswith(b"\0") and (part := sock.recv(4096)):
                answer += part
    except OSError as error:
        raise ScanUnavailable from error
    finally:
        file.seek(0)
    if answer.rstrip(b"\0").endswith(b"OK"):
        return False
    if b"FOUND" in answer:
        return True
    raise ScanUnavailable(answer)
