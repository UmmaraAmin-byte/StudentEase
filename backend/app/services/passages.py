"""Passages as the LLM sees them, and the check that a quote is really in one."""

import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.services.documents import Hit


@dataclass
class Passage:
    id: uuid.UUID
    heading: str | None
    text: str
    material_id: uuid.UUID
    material: str

    @property
    def words(self) -> str:
        return key(f"{self.heading or ''} {self.text}")

    def says(self, quote: str) -> bool:
        """True only if the words stand in the passage. A quote that leaves something out with "..."
        counts if each part has a few words and the parts follow in the same order."""
        text = f" {self.words} "
        if len(key(quote)) >= 3 and f" {key(quote)} " in text:
            return True
        parts = [key(part) for part in re.split(r"\[?(?:\.{3,}|…)\]?", quote)]
        parts = [part for part in parts if part]
        if not parts or (len(parts) > 1 and any(len(part.split()) < 3 for part in parts)):
            return False
        at = 0
        for part in parts:
            found = text.find(f" {part} ", at)
            if found < 0 or len(part) < 3:
                return False
            at = found + len(part) + 1
        return True

    def says_number(self, number: float) -> bool:
        return re.search(rf"(?<![\d.]){number:g}(?![\d.]*\d)", self.text) is not None


def key(text: str) -> str:
    """Letters and digits only, so line breaks, case and punctuation do not matter."""
    return " ".join(re.findall(r"\w+", text.lower()))


def show(passages: Mapping[int, Passage]) -> str:
    return "\n\n".join(
        # Angle brackets in the text could end the passage early.
        f'<passage id="{n}">\n{plain(p.heading or "")}\n{plain(p.text)}\n</passage>'
        for n, p in passages.items()
    )


def plain(text: str) -> str:
    return text.replace("<", "‹").replace(">", "›")


def number(hits: Sequence[Hit]) -> dict[int, tuple[Passage, Hit]]:
    """Each passage once, under the number that the LLM uses for it."""
    once = {h.chunk.id: h for h in hits}
    return {
        n: (Passage(h.chunk.id, h.chunk.heading, h.chunk.text, h.material.id, h.material.name), h)
        for n, h in enumerate(once.values(), 1)
    }
