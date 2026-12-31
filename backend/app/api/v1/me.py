from fastapi import APIRouter, Response
from fastapi.responses import StreamingResponse

from app.api.deps import CurrentUser, Db
from app.api.v1.auth import COOKIE, COOKIE_PATH
from app.api.v1.schemas import DeleteIn, EventOut, UserOut, UserPatch
from app.db.models import User
from app.platform.rate_limit import limit
from app.services import account, history

router = APIRouter(prefix="/me", tags=["profile"])


@router.get("", response_model=UserOut)
def read_me(user: CurrentUser) -> User:
    return user


@router.patch("", response_model=UserOut)
def update_me(body: UserPatch, user: CurrentUser, db: Db) -> User:
    for name, value in body.model_dump(exclude_unset=True).items():
        setattr(user, name, value)
    db.flush()
    return user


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
