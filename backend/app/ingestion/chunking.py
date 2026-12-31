"""Cut a page into passages small enough for the search model (512 tokens)."""

import re
from dataclasses import dataclass

from app.ingestion.pages import Block

MAX_CHARS = 1200
MIN_CHARS = 200


@dataclass
class Passage:
    heading: str | None
    text: str


def split_page(blocks: list[Block], heading: str | None) -> tuple[list[Passage], str | None]:
    """Return the passages, and the heading that is still open at the end of the page."""
    passages: list[Passage] = []
    current: list[str] = []

    def flush() -> None:
        text = "\n".join(current).strip()
        current.clear()
        if text:
            passages.append(Passage(heading, text))

    for block in blocks:
        if block.kind == "heading":
            flush()
            heading = block.text[:300]
            continue
        pieces = _split_table(block.text) if block.kind == "table" else _split_text(block.text)
        for piece in pieces:
            if current and sum(map(len, current)) + len(piece) > MAX_CHARS:
                flush()
            current.append(piece)
    flush()
    # A page with only a title, such as a section slide, must still be found.
    if not passages and heading and any(b.kind == "heading" for b in blocks):
        passages.append(Passage(heading, heading))
    # A very short tail reads better together with the passage before it.
    if len(passages) > 1 and len(passages[-1].text) < MIN_CHARS:
        last, before = passages[-1], passages[-2]
        if last.heading == before.heading and len(before.text) + len(last.text) <= MAX_CHARS:
            before.text += "\n" + last.text
            passages.pop()
    return passages, heading


def _split_text(text: str) -> list[str]:
    if len(text) <= MAX_CHARS:
        return [text]
    pieces: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n(?=[•\-\d])", text):
        for part in _hard_split(sentence):
            if pieces and len(pieces[-1]) + len(part) < MAX_CHARS:
                pieces[-1] += " " + part
            else:
                pieces.append(part)
    return pieces


def _split_table(text: str) -> list[str]:
    """Repeat the header row, so each part of a long table can be understood alone."""
    if len(text) <= MAX_CHARS:
        return [text]
    lines = text.split("\n")
    head = "\n".join(lines[:2])
    if len(head) > MAX_CHARS // 2:
        return _hard_split(text)
    pieces, current = [], ""
    for line in lines[2:]:
        for part in _hard_split(line, MAX_CHARS - len(head)):
            if current and len(head) + len(current) + len(part) > MAX_CHARS:
                pieces.append(head + current)
                current = ""
            current += "\n" + part
    return [*pieces, head + current]


def _hard_split(text: str, size: int = MAX_CHARS) -> list[str]:
    pieces = []
    while len(text) > size:
        cut = text.rfind(" ", size // 2, size)
        cut = cut if cut > 0 else size
        pieces.append(text[:cut])
        text = text[cut:].lstrip()
    return [*pieces, text] if text else pieces
