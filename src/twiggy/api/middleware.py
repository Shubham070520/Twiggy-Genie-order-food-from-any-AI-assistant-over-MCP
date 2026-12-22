"""Request ids, security headers, request logs and the last line of defence for errors."""

import re
import time
from uuid import uuid4

import structlog
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from twiggy.api.errors import error_response

log = structlog.get_logger()
_SAFE_REQUEST_ID = re.compile(r"[\w-]{1,64}", re.ASCII)
# Sent with every response: no framing by other sites, no guessing content types, and no full
# addresses leaked to other sites in the Referer header.
SECURITY_HEADERS = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "content-security-policy": "frame-ancestors 'none'",
    "referrer-policy": "same-origin",
}


class RequestContextMiddleware:
    """Plain ASGI, because Starlette's BaseHTTPMiddleware gets in the way of streaming."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        given = Headers(scope=scope).get("x-request-id", "")
        request_id = given if _SAFE_REQUEST_ID.fullmatch(given) else str(uuid4())
        scope.setdefault("state", {})["request_id"] = request_id
        status: int | None = None

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["x-request-id"] = request_id
                for name, value in SECURITY_HEADERS.items():
                    headers.setdefault(name, value)
            await send(message)

        started = time.perf_counter()
        with structlog.contextvars.bound_contextvars(request_id=request_id):
            try:
                await self.app(scope, receive, send_with_id)
            except Exception:
                log.exception("unhandled error")
                if status is not None:
                    raise  # Part of the reply is already sent, so the connection must be dropped.
                response = error_response(
                    request_id, 500, "INTERNAL_ERROR", "Something went wrong. Please try again."
                )
                await response(scope, receive, send_with_id)
            finally:
                # Headers and query strings can carry secrets, so neither is logged.
                log.info(
                    "request",
                    method=scope["method"],
                    path=scope["path"],
                    status=status,
                    ms=round((time.perf_counter() - started) * 1000),
                )
