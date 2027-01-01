"""One error format for the whole API: {"error": {code, message, fields, request_id}}."""

import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.config import get_settings
from app.platform import counters
from app.platform.security import read_access_token

log = logging.getLogger("examready")


class AppError(Exception):
    def __init__(
        self, status: int, code: str, message: str, fields: dict[str, str] | None = None
    ) -> None:
        super().__init__(message)
        self.status, self.code, self.message, self.fields = status, code, message, fields


class NotFound(AppError):
    def __init__(self, what: str) -> None:
        super().__init__(404, "not_found", f"{what} not found")


def _body(
    request: Request, status: int, code: str, message: str, fields: dict[str, str] | None = None
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", "")
    return JSONResponse(
        {"error": {"code": code, "message": message, "fields": fields, "request_id": request_id}},
        status_code=status,
        headers={"X-Request-ID": request_id},
    )


def _refuse_early(request: Request) -> JSONResponse | None:
    """Files are received before the login is checked, so strangers are stopped here first."""
    if not request.headers.get("content-type", "").startswith("multipart/"):
        return None
    token = request.headers.get("authorization", "").removeprefix("Bearer ")
    if read_access_token(token) is None:
        return _body(request, 401, "login_required", "Please log in")
    length = request.headers.get("content-length", "")
    # The form around the files needs a little space too.
    if not length.isdigit() or int(length) > get_settings().max_batch_bytes + 5_000_000:
        return _body(request, 413, "too_large", "Send at most 500 MB at once")
    return None


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def add_request_id(request: Request, call_next):  # type: ignore[no-untyped-def]
        request.state.request_id = uuid.uuid4().hex
        try:
            response = _refuse_early(request) or await call_next(request)
        except Exception:
            # The request body is not logged, because it can hold personal data.
            counters.add("server_errors")
            log.exception("Unhandled error, request_id=%s", request.state.request_id)
            return _body(request, 500, "server_error", "Something went wrong on our side")
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError) -> JSONResponse:
        return _body(request, exc.status, exc.code, exc.message, exc.fields)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        return _body(request, exc.status_code, "http_error", str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        fields: dict[str, str] = {}
        for err in exc.errors():
            parts = [str(p) for p in err["loc"] if p not in ("body", "query", "path")]
            fields[".".join(parts) or "form"] = err["msg"].removeprefix("Value error, ")
        return _body(request, 422, "invalid_input", "Some fields need attention", fields)
