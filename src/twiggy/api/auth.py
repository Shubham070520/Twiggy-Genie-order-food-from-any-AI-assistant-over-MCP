"""Who is calling. One rule for every route: a bearer token, or else the web session cookie.

The user id always comes from the token. No route accepts one as input.
"""

from dataclasses import dataclass, field
from typing import Annotated
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import Depends, HTTPException, Request, Response

from twiggy.api.limits import Limits, RateLimiter
from twiggy.config import Settings
from twiggy.domain import accounts
from twiggy.domain.shop import Shop
from twiggy.domain.types import TokenKind

COOKIE = "twiggy_session"
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
# The Vite dev server forwards API calls but keeps its own origin.
_DEV_ORIGINS = {"http://localhost:5173", "http://127.0.0.1:5173"}


@dataclass(frozen=True)
class Caller:
    user_id: UUID
    kind: TokenKind
    by_cookie: bool
    # The raw token, so Genie can call /mcp as this user. Never logged or returned.
    token: str = field(repr=False)


def shop(request: Request) -> Shop:
    found: Shop = request.app.state.shop
    return found


def settings(request: Request) -> Settings:
    found: Settings = request.app.state.settings
    return found


def limiter(request: Request) -> RateLimiter:
    found: RateLimiter = request.app.state.limiter
    return found


def limits(request: Request) -> Limits:
    found: Limits = request.app.state.limits
    return found


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}".lower()


def origin_allowed(request: Request, required: bool) -> bool:
    """Stops other sites from using the session cookie to make changes."""
    config = settings(request)
    allowed = {_origin(config.public_url)}
    if config.app_env == "development":
        allowed |= _DEV_ORIGINS
    sent = request.headers.get("origin") or request.headers.get("referer")
    if not sent or sent == "null":
        return not required
    return _origin(sent) in allowed


def _unauthenticated() -> HTTPException:
    # The same answer for every failure, so it reveals nothing about the token.
    return HTTPException(
        401, "Log in, or send a valid bearer token.", {"www-authenticate": "Bearer"}
    )


async def caller(request: Request) -> Caller:
    header = request.headers.get("authorization")
    if header is not None:
        # An explicit token decides, even when a cookie for another user is also sent.
        scheme, _, raw = header.partition(" ")
        if scheme.lower() != "bearer" or not raw.strip():
            raise _unauthenticated()
        raw = raw.strip()
        found = await accounts.authenticate(shop(request).engine, raw)
        by_cookie = False
    else:
        raw = request.cookies.get(COOKIE, "")
        found = await accounts.authenticate(shop(request).engine, raw) if raw else None
        if found and found[1] != TokenKind.WEB:
            found = None
        by_cookie = True
    if found is None:
        raise _unauthenticated()
    if by_cookie and request.method not in _SAFE_METHODS and not origin_allowed(request, True):
        raise HTTPException(403, "This request did not come from the Twiggy web app.")
    limiter(request).hit(f"user:{found[0]}", limits(request).api_per_user)
    return Caller(found[0], found[1], by_cookie, raw)


async def web_session(found: Annotated[Caller, Depends(caller)]) -> Caller:
    """For changes that must not be made by an assistant, such as removing an allergy."""
    if not found.by_cookie:
        raise HTTPException(403, "This can only be changed in the Twiggy web app.")
    return found


def set_session(response: Response, request: Request, raw: str) -> None:
    response.set_cookie(
        COOKIE,
        raw,
        max_age=int(accounts.TOKEN_LIFETIME[TokenKind.WEB].total_seconds()),
        httponly=True,
        secure=settings(request).public_url.startswith("https://"),
        samesite="lax",
        path="/",
    )


def clear_session(response: Response, request: Request) -> None:
    response.delete_cookie(
        COOKIE,
        httponly=True,
        secure=settings(request).public_url.startswith("https://"),
        samesite="lax",
        path="/",
    )


CallerDep = Annotated[Caller, Depends(caller)]
WebSessionDep = Annotated[Caller, Depends(web_session)]
ShopDep = Annotated[Shop, Depends(shop)]
