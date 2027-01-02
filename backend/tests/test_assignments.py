"""Assignments in the student's own template. The LLM's answers are scripted, as in
test_assistant.py, so these tests show what the code does with good and bad drafts."""

import io
import json
import re
import zipfile
from datetime import UTC, datetime

import httpx
import pytest
from docx import Document
from docx.shared import Pt
from pydantic import SecretStr

from app.config import get_settings
from app.ingestion.filetypes import BadFile
from app.platform import llm
from app.services import assignment_file, assignments, drafts
from app.services.assignment_file import Content, Part
from tests.conftest import Student
from tests.files import picture
from tests.test_topics import allow

NOTES = b"""Unit testing checks one part of a program alone. Developers write it first.

Integration testing checks that parts work together. It finds wrong interfaces."""
UNIT = "Unit testing checks one part of a program alone."
SHEET = """Software Quality, Assignment 2. Submit before Friday.
Question 1: Explain unit testing with an example. (5 marks)
Question 2: Write a function that adds two numbers and test it. (10 marks)"""
ASKED = ["Explain unit testing with an example.", "Write a function that adds two numbers"]


def old_assignment() -> bytes:
    """What a student might upload: last month's assignment, with a friend's layout."""
    doc = Document()
    doc.sections[0].header.paragraphs[0].text = "Reg No: FA21-BSE-001"
    doc.sections[0].header.add_paragraph("Sana Tariq (FA21-BSE-001)")
    doc.add_paragraph().add_run("COMSATS University Islamabad").bold = True
    doc.add_picture(io.BytesIO(picture()))
    doc.add_paragraph("Assignment # 1")
    doc.add_paragraph("Normalisation of Tables")
    line = doc.add_paragraph()
    line.add_run("Name: ").bold = True
    line.add_run("Sana Tariq")
    line.add_run("\tRoll No: FA21-BSE-001")
    doc.add_paragraph().add_run("Submitted To:").bold = True
    doc.add_paragraph("Dr. Old Teacher")
    doc.add_paragraph().add_run("Date:").bold = True
    table = doc.add_table(2, 2)
    for cell, text in zip(
        [c for r in table.rows for c in r.cells],
        ("Course", "Old Course", "Section:", "BSE-5A"),
        strict=True,
    ):
        cell.text = text
    doc.add_page_break()
    doc.add_heading("Introduction", 1)
    run = doc.add_paragraph().add_run("The old answer must not stay in the new file. " * 3)
    run.font.name, run.font.size = "Georgia", Pt(13)
    doc.add_picture(io.BytesIO(picture(["Old picture"])))
    doc.add_heading("Question 1", 1)
    doc.add_paragraph("An old answer")
    doc.add_heading("Conclusion", 1)
    doc.add_heading("References", 1)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def words(data: bytes) -> list[str]:
    doc = Document(io.BytesIO(data))
    found = [p.text for p in doc.sections[0].header.paragraphs]
    for block in doc.iter_inner_content():
        if hasattr(block, "rows"):
            found += [c.text for r in block.rows for c in r.cells]
        else:
            found.append(block.text)
    return [f for f in found if f.strip()]


def fetch(student: Student, answer: httpx.Response) -> httpx.Response:
    assert answer.status_code == 200, answer.text
    return student.get(f"https://testserver{answer.json()['url']}")


# --- The template ------------------------------------------------------------------------


def test_an_old_assignment_becomes_a_template() -> None:
    data = old_assignment()
    found = assignment_file.read(data)
    assert {k: found.found(k) for k in ("name", "reg_no", "section", "course", "teacher")} == {
        "name": "Sana Tariq",
        "reg_no": "FA21-BSE-001",
        "section": "BSE-5A",
        "course": "Old Course",
        "teacher": "Dr. Old Teacher",
    }
    assert found.sections == ["Introduction", "*", "Conclusion"] and found.references
    title = next(line.id for line in found.lines if line.text == "Normalisation of Tables")
    facts = {"name": "Ali", "reg_no": "SP27-001", "section": "BSE-6B", "course": "Testing"}
    facts |= {"teacher": "Dr. New", "title": "Kinds of tests", "number": "2", "date": "9 May 2027"}
    parts = [Part("Question 1", "What is it?", "A **bold** word.\n- one\n\n```\na[1] = 2\n```")]
    made = assignment_file.build(
        data, found.start, {title: "title"}, facts, Content("T", "Ali", parts, ["[1]\tL.pdf"])
    )
    assert words(made) == [
        "Reg No: SP27-001",
        "Ali (SP27-001)",
        "COMSATS University Islamabad",
        "Assignment # 2",
        "Kinds of tests",
        "Name: Ali\tRoll No: SP27-001",
        "Submitted To:",
        "Dr. New",
        "Date: 9 May 2027",
        "Course",
        "Testing",
        "Section:",
        "BSE-6B",
        "Question 1",
        "What is it?",
        "A bold word.",
        "•\tone",
        "a[1] = 2",
        "References",
        "[1]\tL.pdf",
    ]
    doc = Document(io.BytesIO(made))
    answer = next(p for p in doc.paragraphs if p.text == "A bold word.")
    assert (answer.runs[0].font.name, answer.runs[0].font.size) == ("Georgia", Pt(13))
    # The logo stays, and the picture of the old answer is not hidden in the file.
    assert len([n for n in zipfile.ZipFile(io.BytesIO(made)).namelist() if "media" in n]) == 1
    assert doc.core_properties.author == "Ali"


@pytest.mark.parametrize(
    "line,key,value",
    [
        ("Student Name : Ali Raza", "name", "Ali Raza"),
        ("Registration No. FA21 is needed", None, None),
        ("Reg. No: ____________", "reg_no", "____________"),
        ("Course Instructor: Dr. Amna", "teacher", "Dr. Amna"),
        ("Submission Date: 1/2/27", "date", "1/2/27"),
        ("Lab No. 4", "number", "4"),
        ("Course Code: CSC-291", "course_code", "CSC-291"),
        ("<Your Name>", "name", "<Your Name>"),
        ("Note: answer all questions", None, None),
        ("Topic: Graphs", "title", "Graphs"),
    ],
)
def test_lines_of_a_cover(line: str, key: str | None, value: str | None) -> None:
    slots = assignment_file._in_line("c0", line)
    assert [(s.key, s.value) for s in slots] == ([(key, value)] if key else [])


def test_a_template_without_a_cover_page_starts_at_the_first_question() -> None:
    doc = Document()
    for text in ("Name: Ali", "Roll No: 12", "Q1. What is a graph?", "A graph is old."):
        doc.add_paragraph(text)
    out = io.BytesIO()
    doc.save(out)
    found = assignment_file.read(out.getvalue())
    assert found.start == 2
    made = assignment_file.build(
        out.getvalue(),
        2,
        {},
        {"name": "Sana", "reg_no": "7"},
        Content("T", "S", [Part("Q1", "", "New.")]),
    )
    assert words(made) == ["Name: Sana", "Roll No: 7", "Q1", "New."]


@pytest.mark.parametrize("kind", assignment_file.STARTERS)
def test_a_plain_template_leaves_out_what_is_empty(kind: str) -> None:
    data = assignment_file.starter(kind)
    found = assignment_file.read(data)
    made = assignment_file.build(
        data, found.start, {}, {"name": "Sana", "title": "Graphs"}, Content("T", "S", [])
    )
    text = words(made)
    assert "Sana" in text and "Graphs" in text and "Section" not in text
    assert "{{" not in " ".join(text)


def test_files_that_cannot_be_a_template_are_refused(student: Student) -> None:
    with pytest.raises(BadFile):
        assignment_file.read(b"PK not a file")
    for name, data in (
        ("cover.pdf", b"%PDF-1.4"),
        ("cover.docx", b"%PDF-1.4"),
        ("a.png", picture()),
    ):
        r = student.post("assignment-templates", files={"file": (name, data)})
        assert r.status_code == 422, r.text
        assert r.json()["error"]["fields"]["file"]


def test_a_template_can_be_corrected_and_tried(student: Student) -> None:
    r = student.post("assignment-templates", files={"file": ("My cover.docx", old_assignment())})
    assert r.status_code == 201, r.text
    template = r.json()
    assert template["name"] == "My cover" and template["in_use"]
    assert template["details"]["reg_no"] == "FA21-BSE-001"
    at = f"assignment-templates/{template['id']}"
    line = next(x["id"] for x in template["lines"] if x["text"] == "Normalisation of Tables")
    changed = student.patch(
        at, json={"choices": {line: "title"}, "details": {"name": "Ali"}}
    ).json()
    assert next(x for x in changed["lines"] if x["id"] == line)["slots"][0]["key"] == "title"
    text = words(fetch(student, student.post(f"{at}/sample?format=docx")).content)
    assert "The title of your assignment" in text and "Question 2" in text
    for bad in ({"choices": {line: "bank"}}, {"sections": ["Intro"]}, {"details": {"x": "y"}}):
        assert student.patch(at, json=bad).status_code == 422

    second = student.post("assignment-templates/starter", json={"kind": "lab_report"}).json()
    assert [t["id"] for t in student.get("assignment-templates").json()] == [
        second["id"],
        template["id"],
    ]
    student.patch(at, json={"use": True})
    assert student.get("assignment-templates").json()[0]["id"] == template["id"]
    assert student.delete(at).status_code == 204
    assert student.get(at).status_code == 404


# --- The draft ---------------------------------------------------------------------------


class Writer:
    """Stands in for Gemini: splits SHEET and gives the prepared pieces."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []
        self.questions = list(ASKED)
        self.pieces: list[tuple[str, str]] = [("It tests one part.", UNIT), ("From elsewhere.", "")]
        self.add = ["a screenshot of the output"]
        self.skip: set[int] = set()
        self.status = [200]

    def __call__(self, url: str, **kwargs: dict) -> httpx.Response:
        body = kwargs["json"]
        rule = body["systemInstruction"]["parts"][0]["text"]
        material = body["contents"][0]["parts"][0]["text"]
        self.sent.append((rule, material))
        request = httpx.Request("POST", url)
        status = self.status.pop(0) if len(self.status) > 1 else self.status[0]
        if status != 200:
            return httpx.Response(status, request=request)
        found = re.findall(r'<passage id="(\d+)">\n(.*?)\n</passage>', material, re.S)

        def at(quote: str) -> int:
            return next((int(n) for n, p in found if quote in p), 1)

        pieces = [
            {"text": t, "citations": [{"passage": at(q), "quote": q}] if q else []}
            for t, q in self.pieces
        ]
        answer: dict = {"pieces": pieces, "add_yourself": self.add}
        if rule.startswith("Split"):
            answer = {
                "title": "Kinds of tests",
                "parts": [
                    {"label": f"Question {i}", "question": q, "marks": 5.0}
                    for i, q in enumerate(self.questions, 1)
                ],
            }
        elif rule.startswith("Write a first draft"):
            viva = [{"question": "Why alone?", "answer": "To find the place of the fault."}]
            answer = {
                "parts": [
                    {"part": int(n), **answer, "viva": viva}
                    for n in re.findall(r'<part id="(\d+)"', material)
                    if int(n) not in self.skip
                ]
            }
        reply = {"candidates": [{"content": {"parts": [{"text": json.dumps(answer)}]}}]}
        return httpx.Response(200, json=reply, request=request)


@pytest.fixture
def writer(monkeypatch: pytest.MonkeyPatch) -> Writer:
    fake = Writer()
    monkeypatch.setattr(get_settings(), "gemini_api_key", SecretStr("test-key"))
    monkeypatch.setattr(llm.httpx, "post", fake)
    monkeypatch.setattr(llm.time, "sleep", lambda _: None)
    return fake


@pytest.fixture
def course(student: Student, writer: Writer) -> str:
    allow(student)
    course = student.new_course()
    student.upload_one(course, "notes.txt", NOTES)
    return course


def make(student: Student, course: str, **body: object) -> dict:
    r = student.post(f"courses/{course}/assignments", json={"brief": SHEET} | body)
    assert r.status_code == 201, r.text
    return student.get(f"assignments/{r.json()['id']}").json()


def download(student: Student, made: dict) -> list[str]:
    r = student.post(f"assignments/{made['id']}/file")
    assert r.status_code == 200, r.text
    return words(fetch(student, r).content)


def test_from_the_sheet_to_the_file(student, course, writer) -> None:  # type: ignore[no-untyped-def]
    student.post("assignment-templates", files={"file": ("My cover.docx", old_assignment())})
    made = make(student, course, number="2", teacher="Dr. Amna", due_on="2027-05-09")
    assert (made["stage"], made["title"], made["template"]) == (
        "ready",
        "Kinds of tests",
        "My cover",
    )
    assert [p["heading"] for p in made["parts"]] == [
        "Introduction",
        "Question 1",
        "Question 2",
        "Conclusion",
    ]
    one = made["parts"][1]
    assert (
        one["text"]
        == "It tests one part. [1]\n\nFrom elsewhere.\n\n[Add: a screenshot of the output]"
    )
    assert one["viva"][0]["question"] == "Why alone?" and not made["parts"][0]["viva"]
    (source,) = made["sources"]  # the same words of the same page get one number
    assert source["quote"] == UNIT and source["material_name"] == "notes.txt"
    kinds = {c["kind"] for c in made["checks"] if c["part_id"] == one["id"]}
    assert kinds == {"add", "unchanged", "no_source"}

    r = student.patch(f"assignment-parts/{one['id']}", json={"text": "My own words [1]."})
    assert not [c for c in r.json()["checks"] if c["part_id"] == one["id"]]
    text = download(student, made)
    assert "My own words [1]." in text and "[1]\tnotes.txt, Part 1" in text
    for fact in ("Dr. Amna", "Software Quality", "Date: 9 May 2027", "Assignment # 2"):
        assert fact in text
    assert "The old answer" not in " ".join(text)
    # Name and number of the student are never sent to the AI.
    assert not [m for _, m in writer.sent if "FA21" in m or "Sana" in m]

    # The next one needs only the questions.
    after = student.get(f"courses/{course}/assignments/next").json()
    assert after == {"number": "3", "teacher": "Dr. Amna"}
    again = make(student, course)
    assert (again["template"], again["teacher"]) == ("My cover", "Dr. Amna")
    assert "Name: Sana Tariq\tRoll No: FA21-BSE-001" in download(student, again)


@pytest.mark.parametrize(
    ("sheet", "number"),
    [
        ("Database Systems - Assignment 2\nQ1. Explain", "2"),
        ("ASSIGNMENT NO. 03", "3"),
        ("Assignment # 4: Graphs", "4"),
        ("Lab Report 12", "12"),
        ("This assignment 10% of the grade", ""),
        ("Assignment: 1. Explain testing", ""),
        ("Assignment\n1. Explain testing", ""),
        ("Assignment 10 marks", ""),
    ],
)
def test_the_number_comes_from_the_sheet(sheet: str, number: str) -> None:
    assert assignments.number_on(sheet) == number


def test_a_question_sees_the_answers_it_builds_on(student, course, writer) -> None:  # type: ignore[no-untyped-def]
    writer.questions = ASKED
    first = make(student, course, brief="Assignment 7\n" + SHEET.split("\n", 1)[1])
    assert first["number"] == "7"
    assert make(student, course, brief=SHEET.split("\n", 1)[1])["number"] == "8"
    # Introduction and both questions come first. The conclusion knows their answers.
    drafts_sent = [m for rule, m in writer.sent if rule.startswith("Write a first draft")]
    assert "<finished" not in drafts_sent[0]
    assert '<finished name="Question 2">\nIt tests one part.' in drafts_sent[1]
    assert "[1]" not in drafts_sent[1]
    two = first["parts"][2]["id"]
    student.post(f"assignment-parts/{two}/again", json={"wish": "shorter"})
    assert '<finished name="Question 1">' in writer.sent[-1][1]
    assert '<finished name="Question 2">' not in writer.sent[-1][1]


@pytest.mark.parametrize(
    ("written", "shown"),
    [
        (
            "CREATE TABLE A (Id INT); INSERT INTO A VALUES ('x; SELECT 1'); SELECT * FROM A;",
            "```\nCREATE TABLE A (Id INT);\nINSERT INTO A VALUES ('x; SELECT 1');\nSELECT * FROM A;\n```",
        ),
        ("```sql\nSELECT 1; SELECT 2;\n```", "```\nSELECT 1;\nSELECT 2;\n```"),
        ("```\nx = 1; y = 2;\n```", "```\nx = 1; y = 2;\n```"),
        ("SELECT reads rows from a table.", "SELECT reads rows from a table."),
        ("Select the rows; then sort them;", "Select the rows; then sort them;"),
    ],
)
def test_sql_gets_a_line_for_each_statement(written: str, shown: str) -> None:
    assert drafts._sql(written) == shown


def test_a_question_does_not_repeat_its_label(student, course, writer) -> None:  # type: ignore[no-untyped-def]
    writer.questions = ["Question 1: " + ASKED[0], "Question 2: " + ASKED[1]]
    made = make(student, course)
    assert [p["question"] for p in made["parts"]][1:3] == ASKED


def test_an_answer_of_code_alone_is_marked_too(student, course, writer) -> None:  # type: ignore[no-untyped-def]
    writer.pieces = [("```\nprint(1)\n```", "")]
    made = make(student, course)
    one = made["parts"][1]["id"]
    texts = {c["text"] for c in made["checks"] if c["part_id"] == one}
    assert "Nothing here is from your documents" in texts


def test_a_source_or_a_question_that_was_made_up_is_not_kept(student, course, writer) -> None:  # type: ignore[no-untyped-def]
    writer.pieces = [("Invented [7].", "Testing was invented in 1950"), ("x = a[1]", "")]
    writer.questions = [ASKED[0], "Describe the history of the moon landing in detail."]
    made = make(student, course)
    asked = [p for p in made["parts"] if p["question"]]
    assert [p["question"] for p in asked] == [ASKED[0]]
    assert asked[0]["text"].startswith("Invented.\n\nx = a[1]")
    assert made["sources"] == []


def test_without_a_numbered_question_the_whole_sheet_is_the_question(
    student, course, writer
) -> None:  # type: ignore[no-untyped-def]
    writer.questions = []
    made = make(student, course, brief="Write about testing.")
    assert [p["question"] for p in made["parts"] if p["question"]] == ["Write about testing."]


def test_a_draft_goes_on_where_it_stopped(student, course, writer) -> None:  # type: ignore[no-untyped-def]
    writer.status = [200, 200, 400]  # the sheet, the first three parts, and then a failure
    made = make(student, course)
    assert made["stage"] == "failed" and "busy" in made["note"]
    assert [p["drafted"] for p in made["parts"]] == [True, True, True, False]
    assert student.post(f"assignments/{made['id']}/file").status_code == 409
    writer.status, before = [200], len(writer.sent)
    r = student.post(f"assignments/{made['id']}/retry")
    assert r.status_code == 202, r.text
    assert r.json()["stage"] == "ready"
    assert len(writer.sent) == before + 1
    assert student.post(f"assignments/{made['id']}/retry").status_code == 409


def test_a_part_that_the_ai_left_out_is_named(student, course, writer) -> None:  # type: ignore[no-untyped-def]
    writer.skip = {1}
    made = make(student, course)
    assert made["stage"] == "ready" and "Introduction" in made["note"]
    assert "empty" in {c["kind"] for c in made["checks"]}


def test_an_answer_can_be_written_again_and_brought_back(student, course, writer) -> None:  # type: ignore[no-untyped-def]
    made = make(student, course)
    part = made["parts"][1]
    at = f"assignment-parts/{part['id']}"
    assert student.post(f"{at}/undo").status_code == 409
    student.patch(at, json={"text": "My words. [1]"})
    writer.pieces, writer.add = [("Shorter.", UNIT)], []
    r = student.post(f"{at}/again", json={"wish": "Make it shorter"})
    assert r.status_code == 200, r.text
    assert r.json()["parts"][1]["text"] == "Shorter. [1]"
    assert "<present_answer>\nMy words.\n" in writer.sent[-1][1]
    assert student.post(f"{at}/undo").json()["parts"][1]["text"] == "My words. [1]"
    writer.status = [429]
    assert student.post(f"{at}/again", json={"wish": "x"}).status_code == 503


def test_an_uploaded_sheet_is_read_but_is_no_source(student, course, writer) -> None:  # type: ignore[no-untyped-def]
    sheet = student.upload_one(course, "sheet.txt", SHEET.encode())
    made = make(student, course, brief="", material_id=sheet["id"])
    assert "Explain unit testing" in made["brief"]
    drafted = [m for rule, m in writer.sent if rule.startswith("Write a first draft")]
    assert drafted and not [m for m in drafted if "Submit before Friday" in m.split("<course>")[0]]
    r = student.post(f"courses/{course}/assignments", json={})
    assert r.status_code == 422 and "brief" in r.json()["error"]["fields"]


def test_deleting_a_document_leaves_the_text_and_says_so(student, course, writer) -> None:  # type: ignore[no-untyped-def]
    made = make(student, course)
    student.delete(f"materials/{made['sources'][0]['material_id']}")
    after = student.get(f"assignments/{made['id']}").json()
    assert after["sources"] == []
    assert after["parts"][1]["text"] == made["parts"][1]["text"]
    assert "source_gone" in {c["kind"] for c in after["checks"]}


def test_ai_needs_permission_and_the_list_shows_what_is_due(student, course, writer) -> None:  # type: ignore[no-untyped-def]
    late = make(student, course, due_on="2027-06-01")
    soon = make(student, course, due_on="2027-05-01")
    assert [a["id"] for a in student.get("me/assignments").json()] == [soon["id"], late["id"]]
    done = student.patch(f"assignments/{soon['id']}", json={"handed_in": True}).json()
    assert done["handed_in_at"]
    assert [a["id"] for a in student.get("me/assignments").json()] == [late["id"]]
    assert student.delete(f"assignments/{late['id']}").status_code == 204
    assert student.get(f"assignments/{late['id']}").status_code == 404
    student.put(
        "me/consents", json={"handwriting_llm": False, "model_training": False, "course_llm": False}
    )
    r = student.post(f"courses/{course}/assignments", json={"brief": SHEET})
    assert r.status_code == 409


def test_the_pdf_shows_the_same(student, course, writer) -> None:  # type: ignore[no-untyped-def]
    made = make(student, course, title="Kinds of tests")
    pdf = fetch(student, student.post(f"assignments/{made['id']}/file?format=pdf"))
    assert pdf.content.startswith(b"%PDF") and pdf.headers["content-type"] == "application/pdf"


def test_source_numbers_and_code_are_told_apart() -> None:
    assert drafts.MARK.findall("One [1]. Two [2] [12]. a[3] f(x)[4]") == ["1", "2", "12"]
    assert (
        drafts._unmarked("One [1].\n```\nprint([1])\n```\n`[2]`")
        == "One.\n```\nprint([1])\n```\n`[2]`"
    )


def test_the_date_is_today_without_a_deadline(student, course, writer) -> None:  # type: ignore[no-untyped-def]
    text = download(student, make(student, course))
    assert f"{datetime.now(UTC):%B %Y}" in " ".join(text)
