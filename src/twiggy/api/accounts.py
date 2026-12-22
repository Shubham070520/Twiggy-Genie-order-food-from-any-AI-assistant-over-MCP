"""Sign-up, login, profile, MCP tokens and the eval token contract."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from twiggy.api.auth import (
    COOKIE,
    CallerDep,
    ShopDep,
    WebSessionDep,
    clear_session,
    limiter,
    limits,
    origin_allowed,
    set_session,
)
from twiggy.api.limits import client_address
from twiggy.domain import accounts
from twiggy.domain.accounts import (
    AccountView,
    Credentials,
    EvalProfile,
    ProfileInput,
    ProfileView,
    TokenStatus,
)
from twiggy.domain.types import TokenKind

router = APIRouter(prefix="/api")


class Token(BaseModel):
    token: str


class NewMcpToken(BaseModel):
    token: str
    note: str = "Shown once. Use it as a bearer token for /mcp. Creating a new one ends this one."


async def _same_site(request: Request) -> None:
    # Stops another site from logging a visitor in to an account of its choosing.
    if not origin_allowed(request, required=False):
        raise HTTPException(403, "This request did not come from the Twiggy web app.")


SameSite = Depends(_same_site)


@router.post("/eval/token", tags=["eval"])
async def eval_token(profile: EvalProfile, request: Request, shop: ShopDep) -> Token:
    """Creates a fresh user with this profile, for automated tests. Use the token for /mcp."""
    rules = limits(request)
    limiter(request).hit("eval:*", rules.eval_token_overall)
    limiter(request).hit(f"eval:{client_address(request)}", rules.eval_token)
    return Token(token=await accounts.create_eval_user(shop.engine, profile))


@router.post("/auth/signup", status_code=201, dependencies=[SameSite], tags=["account"])
async def sign_up(
    credentials: Credentials, request: Request, response: Response, shop: ShopDep
) -> AccountView:
    rules = limits(request)
    limiter(request).hit("signup:*", rules.sign_up_overall)
    limiter(request).hit(f"signup:{client_address(request)}", rules.sign_up)
    user_id = await accounts.sign_up(shop.engine, credentials)
    set_session(response, request, await accounts.issue_token(shop.engine, user_id, TokenKind.WEB))
    return await accounts.get_account(shop.engine, user_id)


@router.post("/auth/login", dependencies=[SameSite], tags=["account"])
async def log_in(
    credentials: Credentials, request: Request, response: Response, shop: ShopDep
) -> AccountView:
    rules = limits(request)
    limiter(request).hit(f"login:{client_address(request)}", rules.log_in_per_address)
    limiter(request).hit(f"login:{credentials.email}", rules.log_in_per_account)
    user_id = await accounts.log_in(shop.engine, credentials)
    set_session(response, request, await accounts.issue_token(shop.engine, user_id, TokenKind.WEB))
    return await accounts.get_account(shop.engine, user_id)


@router.post("/auth/logout", status_code=204, tags=["account"])
async def log_out(_caller: WebSessionDep, request: Request, shop: ShopDep) -> Response:
    await accounts.revoke_token(shop.engine, request.cookies.get(COOKIE, ""))
    response = Response(status_code=204)
    clear_session(response, request)
    return response


@router.get("/profile", tags=["account"])
async def get_profile(caller: CallerDep, shop: ShopDep) -> AccountView:
    return await accounts.get_account(shop.engine, caller.user_id)


@router.put("/profile", tags=["account"])
async def put_profile(profile: ProfileInput, caller: WebSessionDep, shop: ShopDep) -> ProfileView:
    """Only in the web app, so an assistant cannot remove an allergy or relax a diet."""
    return await accounts.save_profile(shop.engine, caller.user_id, profile)


@router.get("/mcp-tokens", tags=["account"])
async def mcp_token_status(caller: WebSessionDep, shop: ShopDep) -> TokenStatus:
    return await accounts.mcp_token_status(shop.engine, caller.user_id)


@router.post("/mcp-tokens", status_code=201, tags=["account"])
async def new_mcp_token(caller: WebSessionDep, shop: ShopDep) -> NewMcpToken:
    return NewMcpToken(token=await accounts.replace_mcp_token(shop.engine, caller.user_id))


@router.delete("/mcp-tokens", status_code=204, tags=["account"])
async def revoke_mcp_tokens(caller: WebSessionDep, shop: ShopDep) -> Response:
    await accounts.revoke_mcp_tokens(shop.engine, caller.user_id)
    return Response(status_code=204)
