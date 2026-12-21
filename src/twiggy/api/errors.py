"""One JSON shape for every error, with nothing internal in it."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

from twiggy.api.schemas import ErrorBody

_CODES = {
    401: "UNAUTHENTICATED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    429: "RATE_LIMITED",
    503: "UNAVAILABLE",
}
_MESSAGES = {404: "There is nothing at this address."}


def _code_for(status: int) -> str:
    return _CODES.get(status, "BAD_REQUEST" if status < 500 else "INTERNAL_ERROR")


def error_response(
    request_id: str, status: int, code: str, message: str, headers: dict[str, str] | None = None
) -> JSONResponse:
    body = ErrorBody(code=code, message=message, request_id=request_id)
    return JSONResponse(body.model_dump(), status_code=status, headers=headers)


async def _on_http_error(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, HTTPException)  # noqa: S101
    return error_response(
        request.state.request_id,
        error.status_code,
        _code_for(error.status_code),
        _MESSAGES.get(error.status_code, str(error.detail)),
        dict(error.headers or {}),
    )


async def _on_invalid_request(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, RequestValidationError)  # noqa: S101
    # Name the fields but do not echo what was sent.
    fields = sorted({".".join(str(part) for part in e["loc"][1:]) for e in error.errors()} - {""})
    if any(e["type"] == "json_invalid" for e in error.errors()) or not fields:
        message = "The request could not be read."
    else:
        message = f"Check these fields: {', '.join(fields)}."
    return error_response(request.state.request_id, 400, "BAD_REQUEST", message)


def add_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(HTTPException, _on_http_error)
    app.add_exception_handler(RequestValidationError, _on_invalid_request)
