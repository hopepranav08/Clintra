"""Application errors and the handlers that turn them into safe JSON responses.

Every error body has the same shape: {"error": {"code", "message", "request_id"}}.
Internal details never reach the client; they go to the log with the request id.
"""

from datetime import datetime

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .log import request_id_var


class AppError(Exception):
    status: int = 400
    code: str = "bad_request"
    message: str = "Bad request."

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        status: int | None = None,
        headers: dict[str, str] | None = None,
    ):
        self.message = message or self.message
        self.code = code or self.code
        self.status = status or self.status
        self.headers = headers or {}
        super().__init__(self.message)


class NotFound(AppError):
    status, code, message = 404, "not_found", "Not found."


class Forbidden(AppError):
    status, code, message = 403, "forbidden", "You don't have access to this."


class Unauthorized(AppError):
    status, code, message = 401, "not_authenticated", "Please log in."


class Conflict(AppError):
    status, code, message = 409, "conflict", "That conflicts with existing data."


class RateLimited(AppError):
    status, code, message = 429, "rate_limited", "Too many requests. Please slow down."

    def __init__(self, retry_after: int, message: str | None = None):
        super().__init__(message, headers={"Retry-After": str(max(1, retry_after))})
        self.retry_after = retry_after


class QuotaExceeded(AppError):
    status, code = 429, "quota"

    def __init__(self, kind: str, resets_at: datetime):
        self.kind = kind
        self.resets_at = resets_at
        msg = (
            "You've used today's AI requests."
            if kind == "user"
            else "Clintra's shared AI capacity for today is used up."
        )
        super().__init__(msg, code="quota" if kind == "user" else "capacity")


class SourceUnavailable(AppError):
    status, code = 502, "source_unavailable"

    def __init__(self, source: str):
        self.source = source
        super().__init__(f"{source} is unavailable right now.")


def _body(code: str, message: str, **extra) -> dict:
    return {
        "error": {"code": code, "message": message, "request_id": request_id_var.get(), **extra}
    }


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError):
        extra = {}
        if isinstance(exc, QuotaExceeded):
            extra["resets_at"] = exc.resets_at.isoformat()
        return JSONResponse(
            _body(exc.code, exc.message, **extra), status_code=exc.status, headers=exc.headers
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        fields = [
            {"loc": [str(p) for p in e.get("loc", [])][1:], "msg": e.get("msg", "")}
            for e in exc.errors()
        ]
        return JSONResponse(
            _body("validation_error", "Some fields are invalid.", fields=fields), status_code=422
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        msg = {404: "Not found.", 405: "Method not allowed."}.get(
            exc.status_code, "Request failed."
        )
        return JSONResponse(_body(code, msg), status_code=exc.status_code)
