"""One JSON shape for every error, with nothing internal in it."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

from twiggy.api.schemas import ErrorBody
from twiggy.domain.errors import DomainError, ErrorCode

_CODES = {
    401: "UNAUTHENTICATED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    429: "RATE_LIMITED",
    503: "UNAVAILABLE",
}
_MESSAGES = {404: "There is nothing at this address."}


def _code_for(status: int) -> str:
    return _CODES.get(status, "BAD_REQUEST" if status < 500 else "INTERNAL_ERROR")


def error_response(
    request_id: str,
    status: int,
    code: str,
    message: str,
    headers: dict[str, str] | None = None,
    next_step: str | None = None,
) -> JSONResponse:
    body = ErrorBody(code=code, message=message, request_id=request_id, next_step=next_step)
    return JSONResponse(body.model_dump(exclude_none=True), status_code=status, headers=headers)


_DOMAIN_STATUS = {
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.INVALID_QUANTITY: 400,
    ErrorCode.INVALID_LOGIN: 401,
    ErrorCode.OUT_OF_AREA: 422,
}


async def _on_domain_error(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, DomainError)  # noqa: S101
    problem = error.problem
    # Most business failures mean the request conflicts with the current state.
    status = _DOMAIN_STATUS.get(problem.code, 409)
    return error_response(
        request.state.request_id, status, problem.code, problem.message, None, problem.next_step
    )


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
    # Name the fields and the rule, but never echo what was sent.
    problems = sorted(
        {
            # A rule about several fields together has no single field to name.
            f"{'.'.join(str(part) for part in e['loc'][1:]) or 'request'} ({_rule(e['msg'])})"
            for e in error.errors()
            if e["type"] != "json_invalid"
        }
    )
    if any(e["type"] == "json_invalid" for e in error.errors()) or not problems:
        message = "The request could not be read."
    else:
        message = f"Check these fields: {'; '.join(problems)}."
    return error_response(request.state.request_id, 400, "BAD_REQUEST", message)


def _rule(message: str) -> str:
    return message.removeprefix("Value error, ").removeprefix("Assertion failed, ")


def add_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, _on_domain_error)
    app.add_exception_handler(HTTPException, _on_http_error)
    app.add_exception_handler(RequestValidationError, _on_invalid_request)
