"""Group orders. The host's routes need their session; a guest's need the link and a guest key.

The link's token and the guest key travel in headers, because paths are written to the logs.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import BaseModel, Field

from twiggy.api.auth import CallerDep, ShopDep, limiter, limits
from twiggy.api.limits import client_address
from twiggy.domain import groups
from twiggy.domain.groups import GroupMenu, GroupView, Guest, HostView, Joined, NewGroup
from twiggy.domain.types import MAX_DISH_QUANTITY


async def _limit_guests(request: Request) -> None:
    limiter(request).hit(f"guest:{client_address(request)}", limits(request).group_per_address)


router = APIRouter(prefix="/api", tags=["group orders"])
guests = APIRouter(
    prefix="/api/group", tags=["group orders"], dependencies=[Depends(_limit_guests)]
)

GroupToken = Annotated[str, Header(alias="x-group-token", min_length=1, max_length=100)]
GuestKey = Annotated[str, Header(alias="x-guest-key", max_length=100)]


class GuestItem(BaseModel):
    dish_id: str = Field(min_length=1, max_length=20)
    quantity: int = Field(1, ge=1, le=MAX_DISH_QUANTITY, strict=True)


@router.post("/group-order", status_code=201)
async def start(new: NewGroup, caller: CallerDep, shop: ShopDep) -> HostView:
    """Starts a group order and returns the token for its link. Any earlier link stops working."""
    return await groups.start(shop.engine, caller.user_id, new)


@router.get("/group-order")
async def current(caller: CallerDep, shop: ShopDep) -> HostView | None:
    return await groups.current(shop.engine, caller.user_id)


@router.delete("/group-order", status_code=204)
async def end(caller: CallerDep, shop: ShopDep) -> Response:
    await groups.end(shop.engine, caller.user_id)
    return Response(status_code=204)


@guests.get("")
async def view(token: GroupToken, shop: ShopDep, key: GuestKey = "") -> GroupView:
    return await groups.view(shop.engine, token, key, speed_kmph=shop.speed_kmph)


@guests.post("/join", status_code=201)
async def join(guest: Guest, token: GroupToken, shop: ShopDep) -> Joined:
    return await groups.join(shop.engine, token, guest)


@guests.get("/menu")
async def menu(
    token: GroupToken,
    shop: ShopDep,
    key: GuestKey = "",
    query: Annotated[str, Query(max_length=100)] = "",
) -> GroupMenu:
    return await groups.menu(shop.engine, token, key, query, speed_kmph=shop.speed_kmph)


@guests.post("/items")
async def add(item: GuestItem, token: GroupToken, shop: ShopDep, key: GuestKey = "") -> GroupView:
    return await groups.add_item(
        shop.engine, token, key, item.dish_id, item.quantity, speed_kmph=shop.speed_kmph
    )


@guests.delete("/items/{dish_id}")
async def remove(dish_id: str, token: GroupToken, shop: ShopDep, key: GuestKey = "") -> GroupView:
    return await groups.remove_item(shop.engine, token, key, dish_id, speed_kmph=shop.speed_kmph)
