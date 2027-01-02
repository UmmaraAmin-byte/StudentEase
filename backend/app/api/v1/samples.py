"""The list of sample students, and a way into their accounts for a demonstration."""

import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response

from app.api.deps import CurrentUser, Db, Limit, Offset
from app.api.v1.auth import start_session
from app.api.v1.schemas import (
    MainAccount,
    SampleOut,
    SamplesOut,
    SampleSummary,
    SemesterSize,
    TokenOut,
)
from app.platform.rate_limit import limit as at_most
from app.services import samples

router = APIRouter(prefix="/samples", tags=["samples"])
log = logging.getLogger("examready")


@router.get("")
def read_samples(
    user: CurrentUser,
    db: Db,
    q: Annotated[str, Query(max_length=100)] = "",
    semester: Annotated[int | None, Query(ge=1, le=8)] = None,
    programme: Annotated[str | None, Query(max_length=160)] = None,
    sort: samples.Sort = samples.Sort.number,
    limit: Limit = 20,
    offset: Offset = 0,
) -> SamplesOut:
    samples.require(db, user)
    found = samples.find(db, q, semester, programme, sort, limit, offset)
    whole = samples.summary(db)
    main = samples.main_account(db)
    return SamplesOut(
        items=[
            SampleOut(
                id=u.id,
                full_name=u.full_name,
                email=u.email,
                registration=s.registration,
                programme=s.programme,
                semester=s.semester,
                courses=s.courses,
                answers=s.answers,
                cgpa=s.cgpa,
                readiness=s.readiness,
            )
            for s, u in found.rows
        ],
        total=found.total,
        summary=SampleSummary(
            students=whole.students,
            courses=whole.courses,
            answers=whole.answers,
            cgpa=whole.cgpa,
            readiness=whole.readiness,
            semesters=[SemesterSize(semester=n, students=c) for n, c in whole.semesters],
            programmes=whole.programmes,
        ),
        main=MainAccount(id=main.id, full_name=main.full_name)
        if main and main.id != user.id
        else None,
    )


@router.post("/{student_id}/open")
def open_sample(student_id: uuid.UUID, user: CurrentUser, response: Response, db: Db) -> TokenOut:
    """Log in as an invented student. It never works for a real one."""
    samples.require(db, user)
    at_most("open-sample", str(user.id), 120)
    student = samples.to_open(db, student_id)
    log.warning("Account %s opened sample student %s", user.id, student.id)
    return start_session(db, response, student)
