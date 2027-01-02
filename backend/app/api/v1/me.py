from fastapi import APIRouter, Response
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, Db
from app.api.v1.auth import COOKIE, COOKIE_PATH
from app.api.v1.schemas import DeleteIn, EventOut, TermsIn, UserOut, UserPatch
from app.db.models import User
from app.platform.rate_limit import limit
from app.services import access, account, history, samples

router = APIRouter(prefix="/me", tags=["profile"])


def _out(db: Session, user: User) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        institution=user.institution,
        programme=user.programme,
        daily_minutes=user.daily_minutes,
        time_zone=user.time_zone,
        role=user.role,
        email_confirmed=user.email_confirmed_at is not None,
        must_confirm_email=access.must_confirm_email(user),
        terms_accepted=access.terms_accepted(user),
        access_until=access.until(user),
        sample=samples.is_sample(db, user.id),
        sees_samples=samples.may_see(db, user),
    )


@router.get("")
def read_me(user: CurrentUser, db: Db) -> UserOut:
    return _out(db, user)


@router.post("/terms")
def accept_terms(_: TermsIn, user: CurrentUser, db: Db) -> UserOut:
    """Needed again when the terms have changed."""
    access.accept_terms(user)
    return _out(db, user)


@router.patch("")
def update_me(body: UserPatch, user: CurrentUser, db: Db) -> UserOut:
    for name, value in body.model_dump(exclude_unset=True).items():
        setattr(user, name, value)
    db.flush()
    return _out(db, user)


@router.delete("", status_code=204)
def delete_me(body: DeleteIn, user: CurrentUser, db: Db, response: Response) -> None:
    """Delete the account and everything in it. Needs the password again."""
    limit("delete", str(user.id), 10)
    account.remove(db, user, body.password)
    response.delete_cookie(COOKIE, path=COOKIE_PATH)


@router.post("/export", response_class=StreamingResponse)
def export(user: CurrentUser, db: Db) -> StreamingResponse:
    """A ZIP file with every record and every uploaded file of the student."""
    limit("export", str(user.id), 5)
    data = account.collect(db, user)
    return StreamingResponse(
        account.pack(data, user.id),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="examready-export.zip"'},
    )


@router.get("/history")
def read_history(user: CurrentUser, db: Db) -> list[EventOut]:
    """The last 100 things done in all courses."""
    return [
        EventOut(
            at=e.at,
            kind=e.kind,
            course=e.course.title,
            text=e.text,
            path=f"/courses/{e.course.id}/{e.page}",
        )
        for e in history.read(db, user.id)
    ]
