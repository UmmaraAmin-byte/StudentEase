from typing import Annotated

from fastapi import APIRouter, Cookie, Request, Response

from app.api.deps import Db
from app.api.v1.schemas import LoginIn, RegisterIn, TokenOut
from app.config import get_settings
from app.db.models import User
from app.errors import AppError
from app.platform.rate_limit import limit
from app.platform.security import create_access_token
from app.services import auth

router = APIRouter(prefix="/auth", tags=["auth"])
COOKIE = "examready_refresh"
COOKIE_PATH = "/api/v1/auth"
RefreshCookie = Annotated[str | None, Cookie(alias=COOKIE)]


def _set_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        COOKIE,
        token,
        max_age=settings.refresh_token_days * 86400,
        path=COOKIE_PATH,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
    )


def _start_session(db: Db, response: Response, user: User) -> TokenOut:
    db.flush()
    _set_cookie(response, auth.issue_refresh_token(db, user.id))
    return TokenOut(access_token=create_access_token(user.id))


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/register", status_code=201)
def register(body: RegisterIn, request: Request, response: Response, db: Db) -> TokenOut:
    limit("register", _ip(request), get_settings().register_attempts_per_window)
    return _start_session(db, response, auth.register(db, **body.model_dump()))


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Db) -> TokenOut:
    allowed = get_settings().login_attempts_per_window
    limit("login", f"{_ip(request)}|{body.email.lower()}", allowed)
    return _start_session(db, response, auth.log_in(db, **body.model_dump()))


@router.post("/refresh")
def refresh(response: Response, db: Db, token: RefreshCookie = None) -> TokenOut:
    rotated = auth.rotate(db, token) if token else None
    if rotated is None:
        # Save a possible session shutdown before the error below rolls back.
        db.commit()
        raise AppError(401, "login_required", "Please log in")
    user_id, new_token = rotated
    _set_cookie(response, new_token)
    return TokenOut(access_token=create_access_token(user_id))


@router.post("/logout", status_code=204)
def logout(response: Response, db: Db, token: RefreshCookie = None) -> None:
    if token:
        auth.log_out(db, token)
    response.delete_cookie(COOKIE, path=COOKIE_PATH)
