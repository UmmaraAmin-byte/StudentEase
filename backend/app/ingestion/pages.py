from typing import Literal

from pydantic import BaseModel

PROGRESS = "progress"  # the reader keeps "pages done/all pages" in a small file of this name


class Block(BaseModel):
    kind: Literal["heading", "text", "table"]
    text: str


class ExtractedPage(BaseModel):
    label: str
    blocks: list[Block]
    method: Literal["text", "ocr"] = "text"
    confidence: float | None = None
    unsure: list[str] = []
    figures: int = 0
    image: str | None = None


class Extraction(BaseModel):
    pages: list[ExtractedPage] = []
    # Set when the file cannot be read. Shown to the student.
    problem: str | None = None


def page_text(blocks: list[Block]) -> str:
    """Text with Markdown headings, so a corrected page can be read back into blocks."""
    parts = [f"## {b.text}" if b.kind == "heading" else b.text for b in blocks]
    return "\n\n".join(p for p in parts if p.strip())


def parse_text(text: str) -> list[Block]:
    blocks = []
    for part in text.replace("\r\n", "\n").split("\n\n"):
        part = part.strip()
        if part.startswith("## "):
            first, _, rest = part[3:].partition("\n")
            blocks.append(Block(kind="heading", text=first.strip()))
            part = rest.strip()
        if part:
            blocks.append(Block(kind="table" if part.startswith("| ") else "text", text=part))
    return blocks
