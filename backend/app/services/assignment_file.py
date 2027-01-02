"""Reads a student's Word template, and writes each new assignment into a copy of it.

A template is any Word file: an empty form, or an assignment that was handed in before. The pages
up to the first answer are its cover. They stay as they are, with their logo, header and fonts.
Only the words that belong to one assignment change, such as the title or the date. Everything
after the cover is replaced, in the same style. None of this is sent to the AI.
"""

import copy
import io
import re
import zipfile
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from docx import Document
from docx.document import Document as Docx
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_COLOR_INDEX
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor
from docx.text.paragraph import Paragraph

from app.ingestion.filetypes import BadFile, detect

MAX_BYTES = 15 * 1024 * 1024
MAX_OPENED = 80 * 1024 * 1024
COVER_BLOCKS = 80  # a cover is looked for in this many paragraphs and tables

# What a cover can hold, and the labels that stand before it. The longest label wins.
LABELS: dict[str, str] = {
    "name": r"(?:student(?:'s|’s|s)?\s+)?(?:full\s+)?names?(?:\s+of\s+student)?"
    r"|(?:submitted|prepared|written)\s+by",
    "reg_no": r"(?:student\s+)?(?:registration|reg|roll|enrol?lment|sap|arid)\.?"
    r"(?:\s*(?:no|number|num|id|#)\.?)*|student\s+(?:id|no|number)\.?",
    "section": r"(?:class\s*(?:/|&|and)\s*)?section|class",
    "semester": r"semester|term|session",
    "programme": r"program(?:me)?|degree(?:\s+program(?:me)?)?|discipline",
    "department": r"department|dept\.?",
    "university": r"university|institut(?:e|ion)",
    "course": r"(?:course|subject)(?:\s+(?:title|name))?",
    "course_code": r"(?:course|subject)\s+(?:code|no|number|id)\.?",
    "teacher": r"(?:submitted|presented)\s+to|(?:course\s+|lab\s+)?(?:instructor|teacher|engineer"
    r"|supervisor|lecturer)(?:['’]?s?\s+name)?|professor",
    "title": r"(?:assignment|lab|project|report)?\s*(?:title|topic)",
    "number": r"(?:assignment|lab|experiment|task)\s*(?:no|number|num|#)\.?",
    "date": r"(?:(?:submission|due)\s+)?date(?:\s+of\s+submission)?|submitted\s+on|dated",
}
KEYS = tuple(LABELS)
# These belong to the student, so they are the same each time. The others come from the assignment.
LASTING = ("name", "reg_no", "section", "semester", "programme", "department", "university")
_ANY = "|".join(f"(?P<{k}>{v})" for k, v in LABELS.items())
_LABEL = re.compile(_ANY, re.I)
_BEFORE_COLON = re.compile(rf"(?:(?<=^)|(?<=\s)|(?<=[|,(]))(?:{_ANY})\s*[:：]", re.I)
_TOKEN = re.compile(r"\{\{\s*([^{}]{2,40}?)\s*\}\}|<([^<>]{2,40})>|\[([^\[\]]{2,40})\]")
_NUMBERED = re.compile(
    r"^\s*(?:lab\s+)?(?:assignment|lab|experiment)(?:\s+(?:report|task))?\s*"
    r"(?:(?:no|number)\.?|#)?\s*[-–:#.]?\s*(\d{1,2}|_+)\s*$",
    re.I,
)
_QUESTION = re.compile(
    r"^\s*(?:q(?:uestion)?|task|problem|exercise|part|activity)\b[\s.:#-]*\d", re.I
)
_SECTIONS = re.compile(
    r"^\s*(?:\d+(?:\.\d+)*[.):]?\s+)?(abstract|introduction|objectives?|aims?|background|theory|"
    r"literature review|tools(?: and \w+)?|equipment|apparatus|requirements|procedure|methodology|"
    r"results?|observations?|discussion|conclusions?|summary|learning outcomes?)\s*[:.]?\s*$",
    re.I,
)
# Sections that stand before the questions. The others come after them.
_FIRST = re.compile(
    r"abstract|intro|objective|aim|background|theory|literature|tool|equip|appar|req", re.I
)
_REFERENCES = re.compile(
    r"^\s*(?:\d+[.)]?\s+)?(?:references?|bibliography|works cited)\s*:?\s*$", re.I
)
_BODY = re.compile(r"\{\{\s*(?:body|content|answers?)\s*\}\}", re.I)
QUESTIONS = "*"  # the place of the questions between the other sections

_P, _T, _TAB, _BR, _R = (qn(f"w:{n}") for n in ("p", "t", "tab", "br", "r"))
_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"


@dataclass
class Slot:
    """A place on the cover that holds one fact."""

    key: str
    line: str
    start: int
    end: int
    value: str
    token: bool = False


@dataclass
class Line:
    id: str  # "c12" on the cover, "h3" in a header or footer
    text: str
    slots: list[Slot]


@dataclass
class Reading:
    lines: list[Line]
    start: int  # the block where the answers begin
    blocks: list[tuple[int, str]]  # the blocks that could be the start, with their first words
    sections: list[str]
    references: bool

    def found(self, key: str) -> str:
        """What the file said before. Lines to write on count as empty."""
        for line in self.lines:
            for slot in line.slots:
                if slot.key == key and not slot.token and slot.value.strip(" _.…-"):
                    return slot.value.strip()
        return ""


@dataclass
class Part:
    heading: str
    question: str
    text: str


@dataclass
class Content:
    title: str
    author: str
    parts: list[Part]
    references: list[str] = field(default_factory=list)


# --- Opening -----------------------------------------------------------------------------


def check(name: str, data: bytes) -> None:
    """Refuse what cannot be a template, with words that help the student."""
    if len(data) > MAX_BYTES:
        raise BadFile(f"A template can be {MAX_BYTES // 1024 // 1024} MB at most")
    if name.lower().endswith((".doc", ".pdf", ".odt", ".rtf", ".dotx", ".docm")):
        raise BadFile("Open it in Word, save it as a Word document (.docx), and add that file")
    if detect(name, io.BytesIO(data)) != "docx":
        raise BadFile("The template must be a Word document (.docx)")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if sum(i.file_size for i in archive.infolist()) > MAX_OPENED:
            raise BadFile("The file is too large when opened")


def _open(data: bytes) -> Docx:
    try:
        doc = Document(io.BytesIO(data))
        _ = doc.element.body, doc.sections[0]
    except Exception as error:  # the parser has many kinds of errors
        raise BadFile("The file is damaged and cannot be opened") from error
    for old in list(doc.element.body.iter(_FALLBACK)):
        old.getparent().remove(old)  # a second copy of each text box, for very old versions of Word
    return doc


def _blocks(doc: Docx) -> list[Any]:
    return [e for e in doc.element.body if e.tag != qn("w:sectPr")]


def _paragraphs(element: Any) -> Iterator[Any]:
    if element.tag == _P:
        yield element
    yield from (p for p in element.iter(_P) if p is not element)


def _cells(p: Any) -> list[tuple[Any, str]]:
    """The text of a paragraph, piece by piece, without text boxes inside it."""
    found = []
    for node in p.iter(_T, _TAB, _BR):
        owner = node.getparent()
        while owner.tag not in (_P, qn("w:tabs")):
            owner = owner.getparent()
        if owner is not p:
            continue
        found.append((node, node.text or "" if node.tag == _T else "\t"))
    return found


def _text(p: Any) -> str:
    return "".join(text for _, text in _cells(p))


def _replace(p: Any, start: int, end: int, new: str) -> None:
    """Change some characters of a paragraph, and keep the look of the first one of them."""
    at, target, before = 0, None, None
    for node, text in _cells(p):
        a, b = max(start - at, 0), min(end - at, len(text))
        if node.tag == _T and at < start <= at + len(text):
            before = (node, start - at)
        if a < b:
            if node.tag != _T:
                node.getparent().remove(node)
            elif target is None:
                target = node
                node.text = text[:a] + new + text[b:]
            else:
                node.text = text[:a] + text[b:]
            if node.tag == _T:
                node.set(qn("xml:space"), "preserve")
        at += len(text)
    if target is not None or not new:
        return
    # There was nothing yet, so the words get a piece of their own after the label.
    run = OxmlElement("w:r")
    if before is None:
        p.append(run)
    else:
        label, cut = before
        old = label.getparent()
        look = old.find(qn("w:rPr"))
        if look is not None:
            look = copy.deepcopy(look)
            for bold in look.findall(qn("w:b")) + look.findall(qn("w:bCs")):
                look.remove(bold)
            run.append(look)
        rest, label.text = (label.text or "")[cut:], (label.text or "")[:cut]
        new = new if label.text.endswith((" ", "\t")) else f" {new}"
        new += rest
        label.set(qn("xml:space"), "preserve")
        old.addnext(run)
    words = OxmlElement("w:t")
    words.text = new
    words.set(qn("xml:space"), "preserve")
    run.append(words)


# --- Finding the facts on a cover ----------------------------------------------------------


def _key(label: str) -> str | None:
    """ "Roll No." is a registration number."""
    words = " ".join(label.split()).strip(" :：*")
    words = re.sub(r"^(?:your|the|enter|insert|write)\s+", "", words, flags=re.I)
    words = re.sub(r"\s+here$", "", words, flags=re.I)
    if words.lower().replace(" ", "_") in KEYS:
        return words.lower().replace(" ", "_")
    return next((k for k, v in LABELS.items() if re.fullmatch(v, words, re.I)), None)


def _kind(match: re.Match[str]) -> str:
    return next(k for k in KEYS if match.group(k))


def _in_line(line: str, text: str) -> list[Slot]:
    """Facts that stand in the same paragraph as their label."""
    slots = []
    labels = list(_BEFORE_COLON.finditer(text))
    for i, label in enumerate(labels):
        end = labels[i + 1].start() if i + 1 < len(labels) else len(text)
        raw = text[label.end() : end]
        # A wide gap ends the value too, because something else can stand at the right.
        raw = re.split(r"(?<=\S)(?:\t|\s{4,})", raw)[0]
        value = raw.strip(" \t,|")
        start = label.end() + (raw.index(value) if value else min(len(raw), 1))
        slots.append(Slot(_kind(label), line, start, start + len(value), value))
    for token in _TOKEN.finditer(text):
        key = _key(next(g for g in token.groups() if g))
        inside = [s for s in slots if s.start <= token.start() and token.end() <= s.end]
        if key and not inside:
            slots.append(Slot(key, line, *token.span(), token.group(), True))
        elif inside:
            inside[0].token = True
    if not slots and (number := _NUMBERED.match(text)):
        slots.append(Slot("number", line, *number.span(1), number.group(1)))
    return slots


_PERSON = ("name", "teacher")


def _scan(paragraphs: Sequence[tuple[str, Any]], choices: Mapping[str, str]) -> list[Line]:
    """Every line with the facts in it. The student's own choice for a line goes first."""
    texts = {line: _text(p) for line, p in paragraphs}
    slots = {line: _in_line(line, text) for line, text in texts.items()}
    order = [line for line, _ in paragraphs]
    cells = {line: _next_cell(p) for line, p in paragraphs}
    ids = {id(p): line for line, p in paragraphs}
    for place, line in enumerate(order):
        text = texts[line].strip()
        if slots[line] and (slots[line][0].value or len(slots[line]) > 1):
            continue
        key = _key(text) if 2 < len(text) < 40 else None
        if key is None:
            continue
        beside = ids.get(id(cells[line])) if cells[line] is not None else None
        below = order[place + 1] if place + 1 < len(order) else None
        other = beside
        if (
            other is None
            and key in _PERSON
            and below
            and line[0] == below[0]
            and texts[below].strip()
        ):
            # "Submitted to" often has the name on the next line.
            other = below if not slots[below] and _key(texts[below]) is None else None
        if other and not slots[other]:
            value = texts[other]
            words = value.strip()
            start = value.index(words) if words else 0
            slots[other] = [Slot(key, other, start, start + len(words), words)]
            slots[line] = []
    _find_again(texts, slots)
    for line, choice in choices.items():
        if line not in texts:
            continue
        if choice in KEYS:
            words = texts[line].strip()
            start = texts[line].index(words)
            slots[line] = [Slot(choice, line, start, start + len(words), words)]
        else:  # "keep" or "remove"
            slots[line] = []
    return [Line(line, texts[line], slots[line]) for line in order]


def _find_again(texts: Mapping[str, str], slots: dict[str, list[Slot]]) -> None:
    """A name or number that was found once can stand elsewhere without a label, as in a footer."""
    known = {
        s.value: s.key
        for found in slots.values()
        for s in found
        if s.key in ("name", "reg_no") and not s.token and len(s.value.strip(" _.-")) > 4
    }
    for line, text in texts.items():
        for value, key in known.items():
            for match in re.finditer(rf"(?<!\w){re.escape(value)}(?!\w)", text):
                start, end = match.span()
                if all(end <= s.start or s.end <= start for s in slots[line]):
                    slots[line].append(Slot(key, line, start, end, value))


def _next_cell(p: Any) -> Any:
    """The first paragraph of the next cell of the table, if the label has a cell of its own."""
    cell = p.getparent()
    if cell is None or cell.tag != qn("w:tc"):
        return None
    beside = cell.getnext()
    while beside is not None and beside.tag == qn("w:tc"):
        found = beside.findall(_P)
        if found:
            text = _text(found[0]).strip()
            if text in (":", "-"):  # some forms give the colon a column of its own
                beside = beside.getnext()
                continue
            return found[0]
        beside = beside.getnext()
    return None


def _margins(doc: Docx) -> list[tuple[str, Any]]:
    kinds = (RELATIONSHIP_TYPE.HEADER, RELATIONSHIP_TYPE.FOOTER)
    parts = [r.target_part for _, r in sorted(doc.part.rels.items()) if r.reltype in kinds]
    found = [p for part in parts for p in part.element.iter(_P)]
    return [(f"h{i}", p) for i, p in enumerate(found)]


def _cover(blocks: Sequence[Any], start: int) -> list[tuple[str, Any]]:
    found = [p for block in blocks[:start] for p in _paragraphs(block)]
    return [(f"c{i}", p) for i, p in enumerate(found)]


def _has_break(block: Any) -> bool:
    if any(br.get(qn("w:type")) == "page" for br in block.iter(_BR)):
        return True
    return block.find(f".//{qn('w:pPr')}/{qn('w:sectPr')}") is not None


def _starts(block: Any) -> bool:
    text = _text(block) if block.tag == _P else ""
    return bool(_QUESTION.match(text) or _SECTIONS.match(text) or _BODY.search(text))


def _find_start(blocks: Sequence[Any]) -> int:
    """The cover ends at the first page break or the first question, or after the last fact."""
    for i, block in enumerate(blocks[:COVER_BLOCKS]):
        if _starts(block):
            return i
        if _has_break(block):
            return i + 1
        if i and block.find(f"{qn('w:pPr')}/{qn('w:pageBreakBefore')}") is not None:
            return i
    last = 0
    for i, block in enumerate(blocks[:COVER_BLOCKS]):
        lines = [(f"c{n}", p) for n, p in enumerate(_paragraphs(block))]
        if any(line.slots for line in _scan(lines, {})):
            last = i + 1
    if last:
        return last
    short = sum(len(_text(p)) for b in blocks for p in _paragraphs(b)) < 600
    return len(blocks) if short else 0


def read(
    data: bytes, start: int | None = None, choices: Mapping[str, str] | None = None
) -> Reading:
    doc = _open(data)
    blocks = _blocks(doc)
    start = _find_start(blocks) if start is None else min(start, len(blocks))
    sections: list[str] = []
    after: list[str] = []
    references = False
    for block in blocks[start:]:
        text = _text(block) if block.tag == _P else ""
        references = references or bool(_REFERENCES.match(text))
        found = _SECTIONS.match(text)
        if found:
            name = found.group(1)[:1].upper() + found.group(1)[1:].lower()
            side = sections if _FIRST.match(name) else after
            if name not in side and len(side) < 4:
                side.append(name)
    shown = []
    for i, block in enumerate(blocks[:COVER_BLOCKS]):
        words = " ".join(" ".join(_text(p) for p in _paragraphs(block)).split())
        if words:
            shown.append((i, words[:90]))
    return Reading(
        lines=_scan(_cover(blocks, start) + _margins(doc), choices or {}),
        start=start,
        blocks=shown,
        sections=[*sections, QUESTIONS, *after],
        references=references,
    )


# --- The text of an answer -----------------------------------------------------------------


@dataclass
class Piece:
    kind: str  # text, bullet, number, code, table or heading
    text: str = ""
    rows: list[list[str]] = field(default_factory=list)


_ROW = re.compile(r"^\s*\|.*\|\s*$")
_RULE = re.compile(r"^\s*\|(?:\s*:?-+:?\s*\|)+\s*$")


def pieces(text: str) -> list[Piece]:
    """Plain text with a few signs: "- " and "1. " for lists, "|" for tables, ``` for code."""
    found: list[Piece] = []
    lines = text.replace("\r\n", "\n").split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if line.strip().startswith("```"):
            code = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1
            found.append(Piece("code", "\n".join(code)))
        elif _ROW.match(line):
            rows = [line]
            while i < len(lines) and _ROW.match(lines[i]):
                rows.append(lines[i])
                i += 1
            cells = [
                [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", r.strip()[1:-1])]
                for r in rows
                if not _RULE.match(r)
            ]
            if cells:
                width = max(map(len, cells))
                found.append(Piece("table", rows=[c + [""] * (width - len(c)) for c in cells]))
        elif bullet := re.match(r"^\s*[-*•]\s+(.*)", line):
            found.append(Piece("bullet", bullet.group(1)))
        elif number := re.match(r"^\s*(\d{1,2}[.)])\s+(.*)", line):
            found.append(Piece("number", f"{number.group(1)}\t{number.group(2)}"))
        elif heading := re.match(r"^\s*#{1,6}\s+(.*)", line):
            found.append(Piece("heading", heading.group(1)))
        elif line.strip():
            found.append(Piece("text", line.strip()))
    return found


# --- Writing -------------------------------------------------------------------------------


@dataclass
class _Look:
    """How the old answers looked: the settings of one heading and of one paragraph."""

    paragraph: Any = None
    letters: Any = None
    style: str | None = None


_PLAIN = ("w:b", "w:bCs", "w:i", "w:iCs", "w:u", "w:highlight", "w:strike", "w:vertAlign", "w:shd")


def _look(p: Any, plain: bool) -> _Look:
    settings = copy.deepcopy(p.find(qn("w:pPr")))
    if settings is not None:
        drop = ("w:sectPr", "w:numPr", "w:pageBreakBefore", "w:rPr")
        for name in drop:
            for node in settings.findall(qn(name)):
                settings.remove(node)
    run = next((r for r in p.iter(_R) if r.find(_T) is not None), None)
    letters = copy.deepcopy(run.find(qn("w:rPr"))) if run is not None else None
    if letters is not None and plain:
        for name in _PLAIN:
            for node in letters.findall(qn(name)):
                letters.remove(node)
    return _Look(settings, letters)


def _is_heading(p: Any) -> bool:
    style = p.find(f"{qn('w:pPr')}/{qn('w:pStyle')}")
    named = style is not None and style.get(qn("w:val"), "").lower().startswith("heading")
    text = _text(p)
    short = len(text) < 90
    return (
        bool(text.strip())
        and short
        and bool(named or _QUESTION.match(text) or _SECTIONS.match(text))
    )


def _looks(doc: Docx, old: Sequence[Any]) -> tuple[_Look, _Look]:
    paragraphs = [b for b in old if b.tag == _P]
    heading = next((_look(p, False) for p in paragraphs if _is_heading(p)), None)
    body = next(
        (
            _look(p, True)
            for p in paragraphs
            if len(_text(p)) > 60
            and not _is_heading(p)
            and p.find(f"{qn('w:pPr')}/{qn('w:numPr')}") is None
        ),
        None,
    )
    if heading is None:
        names = {s.name.lower(): s.name for s in doc.styles if s.name}
        heading = _Look(style=names.get("heading 1"))
    return heading, body or _Look()


class _Writer:
    def __init__(self, doc: Docx, heading: _Look, body: _Look) -> None:
        self.doc, self.heading, self.body = doc, heading, body

    def _paragraph(self, look: _Look) -> Paragraph:
        p = self.doc.add_paragraph()
        if look.paragraph is not None:
            p._p.insert(0, copy.deepcopy(look.paragraph))
        if look.style:
            p.style = look.style
        return p

    def _run(self, p: Paragraph, text: str, look: _Look, **marks: bool) -> Any:
        run = p.add_run(text)
        if look.letters is not None:
            run._r.insert(0, copy.deepcopy(look.letters))
        if marks.get("bold"):
            run.bold = True
        if marks.get("italic"):
            run.italic = True
        if marks.get("code"):
            _code(run)
        if marks.get("open"):
            run.font.highlight_color = WD_COLOR_INDEX.YELLOW
        return run

    def title(self, text: str) -> None:
        p = self._paragraph(self.heading)
        p.paragraph_format.keep_with_next = True
        run = self._run(p, text, self.heading)
        if self.heading.paragraph is None and self.heading.style is None:
            run.bold = True

    def line(
        self, text: str, look: _Look | None = None, p: Paragraph | None = None, **marks: bool
    ) -> Paragraph:
        """Words with **bold**, `code` and [Add: ...] in them."""
        look = look or self.body
        p = p or self._paragraph(look)
        for bit in re.split(r"(\*\*[^*]+\*\*|`[^`]+`|\[Add: [^\]]+\])", text):
            if bit.startswith("**") and len(bit) > 4:
                self._run(p, bit[2:-2], look, **{**marks, "bold": True})
            elif bit.startswith("`") and len(bit) > 2:
                self._run(p, bit[1:-1], look, **marks, code=True)
            elif bit.startswith("[Add: "):
                self._run(p, bit, look, **marks, open=True)
            elif bit:
                self._run(p, bit, look, **marks)
        return p

    def item(self, text: str, hang: float = 0.6) -> None:
        p = self.line(text)
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.left_indent, p.paragraph_format.first_line_indent = Cm(1.2), Cm(-hang)
        p.paragraph_format.tab_stops.add_tab_stop(Cm(1.2))

    def code(self, text: str) -> None:
        p = self._paragraph(_Look())
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.line_spacing = 1
        shade = parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="F2F4F7"/>')
        p._p.get_or_add_pPr().append(shade)
        for i, line in enumerate(text.split("\n")):
            run = p.add_run()
            if i:
                run.add_break(WD_BREAK.LINE)
            run.add_text(line)
            _code(run)

    def table(self, rows: list[list[str]]) -> None:
        table = self.doc.add_table(len(rows), len(rows[0]))
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        _borders(table)
        for r, row in enumerate(rows):
            for c, text in enumerate(row):
                p = self.line(text, p=table.cell(r, c).paragraphs[0], bold=r == 0)
                p.paragraph_format.space_after = Pt(2)
        self.doc.add_paragraph()

    def answer(self, text: str) -> None:
        for piece in pieces(text):
            if piece.kind == "bullet":
                self.item(f"•\t{piece.text}")
            elif piece.kind == "number":
                self.item(piece.text)
            elif piece.kind == "code":
                self.code(piece.text)
            elif piece.kind == "table":
                self.table(piece.rows)
            elif piece.kind == "heading":
                self.line(piece.text, bold=True).paragraph_format.keep_with_next = True
            else:
                p = self.line(piece.text)
                if self.body.paragraph is None:
                    p.paragraph_format.space_after = Pt(8)


def _code(run: Any) -> None:
    run.font.name, run.font.size = "Courier New", Pt(9.5)
    run._r.get_or_add_rPr().get_or_add_rFonts().set(qn("w:cs"), "Courier New")


def _borders(table: Any) -> None:
    sides = ("top", "left", "bottom", "right", "insideH", "insideV")
    lines = "".join(f'<w:{s} w:val="single" w:sz="4" w:space="0" w:color="808080"/>' for s in sides)
    table._tbl.tblPr.append(parse_xml(f"<w:tblBorders {nsdecls('w')}>{lines}</w:tblBorders>"))


def build(
    data: bytes,
    start: int,
    choices: Mapping[str, str],
    values: Mapping[str, str],
    content: Content,
    with_questions: bool = True,
) -> bytes:
    """A new Word file: the cover with these values, and after it the answers."""
    doc = _open(data)
    blocks = _blocks(doc)
    start = min(start, len(blocks))
    paragraphs = _cover(blocks, start) + _margins(doc)
    lines = _scan(paragraphs, choices)
    by_line = dict(paragraphs)
    for line in lines:
        # From the right, so that the places of the others stay true.
        for slot in sorted(line.slots, key=lambda s: -s.start):
            _replace(by_line[line.id], slot.start, slot.end, _clean(values.get(slot.key, "")))
            if slot.token and not values.get(slot.key):
                _drop_row(by_line[line.id])
    for line_id, choice in choices.items():
        if choice == "remove" and line_id in by_line:
            _replace(by_line[line_id], 0, len(_text(by_line[line_id])), "")
    old = blocks[start:]
    heading, body = _looks(doc, old)
    for block in old:
        block.getparent().remove(block)
    if start:
        _cut_after_break(blocks[start - 1])
    writer = _Writer(doc, heading, body)
    for part in content.parts:
        writer.title(_clean(part.heading))
        if with_questions and part.question:
            for piece in pieces(_clean(part.question)):
                if piece.kind == "table":
                    writer.table(piece.rows)
                else:
                    writer.line(piece.text, bold=True)
        writer.answer(_clean(part.text))
    if content.references:
        writer.title("References")
        for reference in content.references:
            writer.item(_clean(reference), 1.0)
    _forget_old_pictures(doc)
    about = doc.core_properties
    about.title, about.author = _clean(content.title)[:250], _clean(content.author)[:250]
    about.last_modified_by, about.comments, about.keywords, about.subject = about.author, "", "", ""
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def _clean(text: str) -> str:
    """XML cannot hold control characters, and a PDF can put them into a question."""
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", text)


def _drop_row(p: Any) -> None:
    """An empty line of our own table says nothing, so it goes."""
    cell = p.getparent()
    row = cell.getparent() if cell is not None and cell.tag == qn("w:tc") else None
    if row is not None and row.tag == qn("w:tr") and len(row.getparent().findall(qn("w:tr"))) > 1:
        row.getparent().remove(row)


def _cut_after_break(block: Any) -> None:
    """Old answers can follow the page break inside the same paragraph."""
    if block.tag != _P:
        return
    breaks = [br for br in block.iter(_BR) if br.get(qn("w:type")) == "page"]
    if not breaks:
        return
    passed = False
    for node in list(block.iter(_T, _BR)):
        if node is breaks[-1]:
            passed = True
        elif passed and node.tag == _T:
            node.text = ""


def _forget_old_pictures(doc: Docx) -> None:
    """Pictures of the old answers would stay hidden inside the file."""
    from lxml import etree

    xml = etree.tostring(doc.element).decode()
    for name, rel in list(doc.part.rels.items()):
        if rel.reltype == RELATIONSHIP_TYPE.IMAGE and f'"{name}"' not in xml:
            del doc.part.rels[name]


# --- Templates to start with -----------------------------------------------------------------

STARTERS = {
    "assignment": ("University assignment", ["Introduction", QUESTIONS, "Conclusion"]),
    "lab_report": ("Lab report", ["Objective", "Tools", QUESTIONS, "Conclusion"]),
}


def starter(kind: str) -> bytes:
    """For a student who has no template yet. It goes through the same steps as an uploaded one."""
    doc = Document()
    page = doc.sections[0]
    page.page_width, page.page_height = Cm(21), Cm(29.7)
    page.left_margin = page.right_margin = page.top_margin = page.bottom_margin = Cm(2.5)
    for name, size in (("Normal", 12), ("Heading 1", 14)):
        style: Any = doc.styles[name]
        style.font.name, style.font.size = "Times New Roman", Pt(size)
        style.font.color.rgb = RGBColor(0, 0, 0)
        fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
        for old in [a for a in fonts.attrib if "Theme" in a]:
            del fonts.attrib[old]
        fonts.set(qn("w:ascii"), "Times New Roman")
        fonts.set(qn("w:hAnsi"), "Times New Roman")

    def centre(text: str, size: int, bold: bool = False, before: int = 0) -> None:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(before), Pt(6)
        run = p.add_run(text)
        run.bold, run.font.size = bold, Pt(size)

    centre("{{university}}", 24, True, 50)
    centre("{{department}}", 14)
    word = "Assignment" if kind == "assignment" else "Lab Report"
    centre(f"{word} {{{{number}}}}", 20, True, 90)
    centre("{{title}}", 16, False, 6)
    doc.add_paragraph().paragraph_format.space_after = Pt(50)
    rows = [
        ("Submitted by", "name"),
        ("Registration No.", "reg_no"),
        ("Programme", "programme"),
        ("Semester", "semester"),
        ("Section", "section"),
        ("Course", "course"),
        ("Course code", "course_code"),
        ("Submitted to", "teacher"),
        ("Date", "date"),
    ]
    table = doc.add_table(len(rows), 2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    _borders(table)
    for i, (label, key) in enumerate(rows):
        for cell, text, width in zip(
            table.rows[i].cells, (label, f"{{{{{key}}}}}"), (5, 9), strict=True
        ):
            cell.width = Cm(width)
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = p.paragraph_format.space_after = Pt(5)
            p.add_run(text).bold = text == label
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
