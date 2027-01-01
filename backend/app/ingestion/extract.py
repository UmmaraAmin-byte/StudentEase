"""Read one file into pages. Runs as its own process: python -m app.ingestion.extract

Files come from outside and the parsers are large, so this process gets no passwords or
keys, a memory limit and a time limit. It talks to the rest of the app through files only.
"""

import csv
import io
import os
import resource
import statistics
import subprocess  # noqa: S404
import sys
import time
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from PIL import Image, ImageOps

from app.ingestion.filetypes import BadFile, decode_text
from app.ingestion.pages import PROGRESS, Block, ExtractedPage, Extraction

MAX_PAGES = 1500
MAX_OCR_PAGES = 400
IMAGE_PAGES = 300  # longer documents keep page pictures only where OCR was used
TABLE_SECONDS = 60  # after that, the other tables are read as plain text
MAX_ROWS = 5000
ROWS_PER_PAGE = 50
UNSURE_BELOW = 0.85
Image.MAX_IMAGE_PIXELS = 80_000_000


def read(path: Path, kind: str, out: Path) -> Extraction:
    if kind in ("doc", "docx", "ppt", "pptx"):
        notes = _speaker_notes(path) if kind == "pptx" else {}
        pages = _read_pdf(_to_pdf(path, out), out, "Slide" if kind.startswith("ppt") else "Page")
        for index, note in notes.items():
            if index < len(pages):
                pages[index].blocks.append(Block(kind="text", text=f"Speaker notes: {note}"))
        return Extraction(pages=pages)
    if kind == "pdf":
        return Extraction(pages=_read_pdf(path, out, "Page"))
    if kind in ("png", "jpeg"):
        return Extraction(pages=[_read_picture(path, out)])
    if kind == "txt":
        return Extraction(pages=_read_text(decode_text(path.read_bytes())))
    if kind == "csv":
        rows = csv.reader(io.StringIO(decode_text(path.read_bytes()), newline=""))
        return Extraction(pages=_table_pages("", rows))
    if kind == "xlsx":
        return Extraction(pages=_read_workbook(path))
    raise BadFile("This file type is not supported")


def _to_pdf(path: Path, out: Path) -> Path:
    profile = (out / "office-profile").as_uri()
    result = subprocess.run(  # noqa: S603
        [  # noqa: S607
            "soffice",
            f"-env:UserInstallation={profile}",
            "--headless",
            "--norestore",
            "--convert-to",
            "pdf",
            "--outdir",
            str(out),
            str(path),
        ],
        capture_output=True,
        timeout=300,
    )
    pdf = out / f"{path.stem}.pdf"
    if result.returncode or not pdf.exists():
        raise BadFile("The document is damaged and cannot be opened")
    return pdf


def _speaker_notes(path: Path) -> dict[int, str]:
    """Notes by position in the PDF, which leaves hidden slides out."""
    from pptx import Presentation

    try:
        slides = [s for s in Presentation(str(path)).slides if s.element.get("show") != "0"]
        found = {}
        for i, slide in enumerate(slides):
            frame = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
            if frame is not None and frame.text.strip():
                found[i] = frame.text.strip()
        return found
    except Exception:  # noqa: BLE001 - notes are a bonus, and the slides are read separately
        return {}


# --- PDF ---------------------------------------------------------------------------------


def _read_pdf(path: Path, out: Path, word: str) -> list[ExtractedPage]:
    try:
        pdf = pdfium.PdfDocument(path)
    except pdfium.PdfiumError as error:
        locked = "password" in str(error).lower()
        raise BadFile(
            "The PDF is protected by a password"
            if locked
            else "The PDF is damaged and cannot be opened"
        ) from error
    if len(pdf) > MAX_PAGES:
        raise BadFile(f"The document has more than {MAX_PAGES} pages. Split it into parts.")
    _tell(out, 0, len(pdf))
    tables = _find_tables(path, [i for i in range(len(pdf)) if _may_have_table(pdf[i])])
    raw = [_page_lines(pdf[i]) for i in range(len(pdf))]
    body = _body_size([line for lines, _, _ in raw for line in lines])
    pages, ocr_used = [], 0
    for i, (lines, figures, letters) in enumerate(raw):
        label = f"{word} {i + 1}"
        scanned = letters < 25 and figures > 0
        image = None
        if scanned or len(pdf) <= IMAGE_PAGES:
            image = out / f"page-{i + 1}.jpg"
            picture = _render(pdf[i], 200 if scanned else 100)
            picture.save(image, quality=80)
        if scanned:
            ocr_used += 1
            if ocr_used > MAX_OCR_PAGES:
                raise BadFile(f"The document has more than {MAX_OCR_PAGES} scanned pages")
            page = _ocr(picture, label)
        else:
            blocks = _blocks(lines, tables.get(i, []), body)
            page = ExtractedPage(label=label, blocks=blocks, figures=figures)
        page.image = image.name if image else None
        pages.append(page)
        _tell(out, i + 1, len(pdf))
    return pages


def _tell(out: Path, done: int, total: int) -> None:
    """Say how far the reading is, for the student who waits."""
    new = out / f"{PROGRESS}.new"
    new.write_text(f"{done}/{total}")
    new.replace(out / PROGRESS)


def _render(page: Any, dpi: int) -> Image.Image:
    # A page can claim to be metres wide, so the picture size is limited too.
    scale = min(dpi / 72, 4000 / max(page.get_size()))
    return page.render(scale=scale).to_pil().convert("RGB")


Line = tuple[str, float, float, float]  # text, letter height, middle x, middle y


def _page_lines(page: Any) -> tuple[list[Line], int, int]:
    text = page.get_textpage()
    lines: list[Line] = []
    chars: list[str] = []
    boxes: list[tuple[float, float, float, float]] = []

    def flush() -> None:
        words = " ".join("".join(chars).split())
        if words and boxes:
            left, right = min(b[0] for b in boxes), max(b[2] for b in boxes)
            bottom, top = min(b[1] for b in boxes), max(b[3] for b in boxes)
            height = statistics.median(b[3] - b[1] for b in boxes)
            lines.append((words, height, (left + right) / 2, (bottom + top) / 2))
        chars.clear()
        boxes.clear()

    for i in range(text.count_chars()):
        code = pdfium_c.FPDFText_GetUnicode(text, i)
        if code in (10, 13):
            flush()
            continue
        if code in (0, 2, 0xFFFE):  # 2 marks a word split by a hyphen at the line end
            continue
        char = chr(code)
        chars.append(char)
        if not char.isspace():
            boxes.append(text.get_charbox(i, loose=True))
    flush()
    page_area = max(page.get_width() * page.get_height(), 1)
    figures = 0
    for item in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE], max_depth=3):
        left, bottom, right, top = item.get_bounds()
        figures += (right - left) * (top - bottom) > page_area * 0.03
    return lines, figures, sum(len(line[0]) for line in lines)


def _body_size(lines: list[Line]) -> float:
    """The letter height used by most of the text in the whole document."""
    weights: dict[float, int] = {}
    for text, height, _, _ in lines:
        size = round(height * 2) / 2
        weights[size] = weights.get(size, 0) + len(text)
    return max(weights, key=lambda s: weights[s]) if weights else 0


def _may_have_table(page: Any) -> bool:
    """A quick look for drawn lines, because the real search takes far longer than all the rest.
    A page with very many lines is a drawing."""
    parts = 0
    for item in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_PATH], max_depth=3):
        parts += max(pdfium_c.FPDFPath_CountSegments(item), 0)
        if parts > 20_000:
            return False
    return parts >= 8  # four lines with a start and an end


def _find_tables(path: Path, wanted: list[int]) -> dict[int, list[tuple[tuple[float, ...], str]]]:
    """Tables with drawn lines, as (box in PDF coordinates, Markdown)."""
    import pdfplumber

    found: dict[int, list[tuple[tuple[float, ...], str]]] = {}
    if not wanted:
        return found
    end = time.monotonic() + TABLE_SECONDS
    try:
        with pdfplumber.open(path, pages=[i + 1 for i in wanted]) as pdf:
            for i, page in zip(wanted, pdf.pages, strict=True):
                if time.monotonic() > end:
                    break
                # Without several lines there is no table, and searching is slow.
                if 4 <= len(page.rects) + len(page.lines) <= 2000:
                    for table in page.find_tables():
                        rows = table.extract()
                        if len(rows) > 1 and len(rows[0]) > 1:
                            x0, top, x1, bottom = table.bbox
                            box = (x0, page.height - bottom, x1, page.height - top)
                            found.setdefault(i, []).append((box, _markdown(rows)))
                page.close()
    except Exception:  # noqa: BLE001 - the words are read without this, only the grid is lost
        return found
    return found


def _markdown(rows: list[Any]) -> str:
    def line(row: Any) -> str:
        cells = (" ".join(str(c if c is not None else "").split()) for c in row)
        return "| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |"

    head, *rest = rows
    return "\n".join([line(head), "| " + " | ".join("---" for _ in head) + " |", *map(line, rest)])


def _blocks(
    lines: list[Line], tables: list[tuple[tuple[float, ...], str]], body: float
) -> list[Block]:
    blocks: list[Block] = []
    placed: set[int] = set()
    for text, height, x, y in lines:
        inside = next(
            (n for n, (b, _) in enumerate(tables) if b[0] <= x <= b[2] and b[1] <= y <= b[3]),
            None,
        )
        if inside is not None:
            if inside not in placed:
                placed.add(inside)
                blocks.append(Block(kind="table", text=tables[inside][1]))
            continue
        # Clearly larger than the body text, short, and made of letters.
        heading = height > body * 1.15 and len(text) <= 150 and any(c.isalpha() for c in text)
        kind = "heading" if heading else "text"
        if blocks and blocks[-1].kind == kind:
            joined = blocks[-1].text + (" " if heading else "\n") + text
            if not heading or len(joined) <= 200:
                blocks[-1].text = joined
                continue
        blocks.append(Block(kind=kind, text=text))
    return blocks


# --- Pictures ----------------------------------------------------------------------------


def _read_picture(path: Path, out: Path) -> ExtractedPage:
    try:
        with Image.open(path) as source:
            # Phone photos are often stored sideways with a note on how to turn them.
            picture = ImageOps.exif_transpose(source).convert("RGB")
    except (OSError, Image.DecompressionBombError, ValueError) as error:
        raise BadFile("The image is damaged or too large") from error
    picture.thumbnail((3000, 3000))
    # Saving again also drops hidden data such as the place where a photo was taken.
    picture.save(out / "page-1.jpg", quality=85)
    page = _ocr(picture, "Image")
    page.image = "page-1.jpg"
    return page


_reader: Any = None


def _ocr(picture: Image.Image, label: str) -> ExtractedPage:
    global _reader
    import numpy
    from rapidocr import RapidOCR

    if _reader is None:
        # Half of the processor, so that the app stays quick for the student meanwhile.
        # Lines are found in a smaller copy of the page and read from the large one.
        threads = max(1, (os.cpu_count() or 2) // 2)
        _reader = RapidOCR(
            params={
                "EngineConfig.onnxruntime.intra_op_num_threads": threads,
                "Det.limit_type": "max",
                "Det.limit_side_len": 1280,
                "Rec.rec_batch_num": 1,  # no short line is filled up to a long one
            }
        )
    result = _reader(numpy.asarray(picture)[:, :, ::-1])
    lines = list(zip(result.txts or (), result.scores or (), strict=True))
    if not lines:
        return ExtractedPage(label=label, blocks=[], method="ocr", confidence=0, figures=1)
    letters = sum(len(t) for t, _ in lines)
    return ExtractedPage(
        label=label,
        blocks=[Block(kind="text", text="\n".join(t for t, _ in lines))],
        method="ocr",
        confidence=round(sum(len(t) * float(s) for t, s in lines) / max(letters, 1), 3),
        unsure=[t for t, s in lines if s < UNSURE_BELOW],
    )


# --- Text and tables ---------------------------------------------------------------------


def _read_text(text: str) -> list[ExtractedPage]:
    """Plain text has no pages, so it is cut into parts of about one page."""
    parts: list[str] = []
    for paragraph in text.replace("\r\n", "\n").split("\n\n"):
        while paragraph.strip():
            piece, paragraph = paragraph[:3000], paragraph[3000:]
            if parts and len(parts[-1]) + len(piece) <= 3000:
                parts[-1] += "\n\n" + piece
            else:
                parts.append(piece)
    if len(parts) > MAX_PAGES:
        raise BadFile("The text file is too long. Split it into parts.")
    return [
        ExtractedPage(label=f"Part {i}", blocks=[Block(kind="text", text=p.strip())])
        for i, p in enumerate(parts, 1)
    ]


def _read_workbook(path: Path) -> list[ExtractedPage]:
    from openpyxl import load_workbook

    try:
        book = load_workbook(path, read_only=True, data_only=True)
        pages = [
            page
            for sheet in book.worksheets
            for page in _table_pages(sheet.title, sheet.iter_rows(values_only=True))
        ]
    except BadFile:
        raise
    except Exception as error:
        raise BadFile("The spreadsheet is damaged and cannot be opened") from error
    return pages


def _table_pages(sheet: str, rows: Any) -> list[ExtractedPage]:
    kept: list[list[str]] = []
    for row in rows:
        cells = ["" if c is None else str(c) for c in row]
        while cells and not cells[-1].strip():
            cells.pop()
        if cells:
            kept.append(cells)
        if len(kept) > MAX_ROWS:
            raise BadFile(f"The table has more than {MAX_ROWS} rows")
    if not kept:
        return []
    width = max(map(len, kept))
    kept = [r + [""] * (width - len(r)) for r in kept]
    head, rest = kept[0], kept[1:]
    pages = []
    for start in range(0, max(len(rest), 1), ROWS_PER_PAGE):
        part = rest[start : start + ROWS_PER_PAGE]
        # Rows are counted without blank ones, and the header row is row 1.
        where = f"rows {start + 2} to {start + 1 + len(part)}" if part else "row 1"
        label = f"{sheet[:80]}, {where}" if sheet else where.capitalize()
        pages.append(
            ExtractedPage(label=label, blocks=[Block(kind="table", text=_markdown([head, *part]))])
        )
    return pages


def main() -> None:
    source, kind, out, memory = sys.argv[1:5]
    limit = int(memory)
    os.nice(10)  # anything that a student waits for goes first
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    folder = Path(out)
    try:
        result = read(Path(source), kind, folder)
    except BadFile as error:
        result = Extraction(problem=str(error))
    (folder / "result.json").write_text(result.model_dump_json())


if __name__ == "__main__":
    main()
