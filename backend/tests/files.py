"""Real sample files, made when a test needs them."""

import io
import subprocess
import tempfile
import zipfile
from pathlib import Path

from docx import Document
from fpdf import FPDF
from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation

LINES = [
    "Regression testing checks that a change",
    "did not break features that worked before.",
    "It is repeated after every fix.",
]


def pdf(*pages: tuple[str, str], table: list[list[str]] | None = None, lock: str = "") -> bytes:
    doc = FPDF()
    for title, body in pages:
        doc.add_page()
        doc.set_font("helvetica", size=22)
        doc.cell(text=title, new_x="LMARGIN", new_y="NEXT")
        doc.set_font("helvetica", size=11)
        doc.multi_cell(0, 6, body, new_x="LMARGIN", new_y="NEXT")
        if table:
            with doc.table() as drawn:
                for row in table:
                    drawn.row(row)
    if lock:
        doc.set_encryption(owner_password=lock, user_password=lock)
    return bytes(doc.output())


def picture(lines: list[str] | None = None, kind: str = "PNG") -> bytes:
    image = Image.new("RGB", (1300, 500), "white")
    font = ImageFont.load_default(44)
    for i, line in enumerate(LINES if lines is None else lines):
        ImageDraw.Draw(image).text((60, 60 + i * 90), line, fill="black", font=font)
    out = io.BytesIO()
    image.save(out, kind)
    return out.getvalue()


def scanned_pdf() -> bytes:
    doc = FPDF()
    doc.add_page()
    doc.image(io.BytesIO(picture()), x=10, y=10, w=190)
    return bytes(doc.output())


def docx() -> bytes:
    doc = Document()
    doc.add_heading("Verification", 1)
    doc.add_paragraph("Verification asks if we built the product right. " * 4)
    doc.add_heading("Validation", 1)
    doc.add_paragraph("Validation asks if we built the right product. " * 4)
    return _saved(doc)


def pptx() -> bytes:
    deck = Presentation()
    for title, body, note in [
        ("Test levels", "Unit, integration, system and acceptance", "Ask about unit tests"),
        ("Coverage", "Statement and branch coverage", ""),
    ]:
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text = title
        slide.placeholders[1].text = body
        if note:
            slide.notes_slide.notes_text_frame.text = note
    return _saved(deck)


def xlsx() -> bytes:
    book = Workbook()
    book.active.title = "Marks"
    book.active.append(["Topic", "Weight"])
    for i in range(60):
        book.active.append([f"Topic {i}", i])
    return _saved(book)


def old_office(content: bytes, new: str, old: str) -> bytes:
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / f"file.{new}"
        source.write_bytes(content)
        command = ["soffice", f"-env:UserInstallation=file://{folder}/profile", "--headless"]
        command += ["--convert-to", old, "--outdir", folder, str(source)]
        subprocess.run(command, check=True, capture_output=True, timeout=120)
        return source.with_suffix(f".{old}").read_bytes()


def zip_of(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return out.getvalue()


def _saved(document) -> bytes:  # type: ignore[no-untyped-def]
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()
