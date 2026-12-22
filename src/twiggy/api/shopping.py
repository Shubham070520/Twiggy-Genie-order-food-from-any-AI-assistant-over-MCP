"""Search, menus, cart and orders. Each route is a thin call into the domain layer."""

from typing import Annotated

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field

from twiggy.api.auth import CallerDep, ShopDep
from twiggy.domain import cart, catalogue, checkout, orders
from twiggy.domain.cart import CartView
from twiggy.domain.catalogue import DishFilters, Menu, SearchFilters, SearchResult
from twiggy.domain.checkout import Placement, Preview
from twiggy.domain.guardrails import StatedConstraints
from twiggy.domain.orders import OrderSummary, OrderView, Tracking
from twiggy.domain.types import MAX_DISH_QUANTITY

router = APIRouter(prefix="/api")

DishId = Annotated[str, Field(min_length=1, max_length=20)]


class AddItem(BaseModel):
    dish_id: DishId
    quantity: int = Field(1, ge=1, le=MAX_DISH_QUANTITY, strict=True)
    constraints: StatedConstraints | None = Field(
        None, description="Limits the user stated in chat. They can only tighten the profile."
    )
    replace_cart: bool = Field(
        False, description="Empty a cart holding another restaurant's dishes first."
    )


class SetQuantity(BaseModel):
    quantity: int = Field(ge=0, le=MAX_DISH_QUANTITY, strict=True, description="0 removes it.")


class PlaceOrder(BaseModel):
    confirmation_id: str = Field(min_length=1, max_length=200)


@router.get("/restaurants", tags=["catalogue"])
async def search(
    filters: Annotated[SearchFilters, Query()], caller: CallerDep, shop: ShopDep
) -> SearchResult:
    return await catalogue.search_restaurants(
        shop.engine, caller.user_id, filters, speed_kmph=shop.speed_kmph
    )


@router.get("/restaurants/{restaurant_id}/menu", tags=["catalogue"])
async def menu(
    restaurant_id: Annotated[str, Field(max_length=20)],
    filters: Annotated[DishFilters, Query()],
    caller: CallerDep,
    shop: ShopDep,
) -> Menu:
    return await catalogue.get_menu(
        shop.engine, caller.user_id, restaurant_id, filters, speed_kmph=shop.speed_kmph
    )


@router.get("/cart", tags=["cart"])
async def view_cart(caller: CallerDep, shop: ShopDep) -> CartView:
    return await cart.view_cart(shop.engine, caller.user_id, speed_kmph=shop.speed_kmph)


@router.post("/cart/items", tags=["cart"])
async def add_item(item: AddItem, caller: CallerDep, shop: ShopDep) -> CartView:
    return await cart.add_to_cart(
        shop.engine,
        caller.user_id,
        item.dish_id,
        item.quantity,
        item.constraints,
        replace_cart=item.replace_cart,
        speed_kmph=shop.speed_kmph,
    )


@router.patch("/cart/items/{dish_id}", tags=["cart"])
async def set_quantity(
    dish_id: Annotated[str, Field(max_length=20)],
    change: SetQuantity,
    caller: CallerDep,
    shop: ShopDep,
) -> CartView:
    return await cart.update_cart_item(
        shop.engine, caller.user_id, dish_id, change.quantity, speed_kmph=shop.speed_kmph
    )


@router.delete("/cart/items/{dish_id}", tags=["cart"])
async def remove_item(
    dish_id: Annotated[str, Field(max_length=20)], caller: CallerDep, shop: ShopDep
) -> CartView:
    return await cart.update_cart_item(
        shop.engine, caller.user_id, dish_id, 0, speed_kmph=shop.speed_kmph
    )


@router.delete("/cart/items", tags=["cart"])
async def clear_cart(caller: CallerDep, shop: ShopDep) -> CartView:
    return await cart.clear_cart(shop.engine, caller.user_id, speed_kmph=shop.speed_kmph)


@router.post("/orders/preview", tags=["orders"])
async def preview(caller: CallerDep, shop: ShopDep) -> Preview:
    """Show this to the user and wait for their yes before placing the order."""
    return await checkout.preview_order(shop, caller.user_id)


@router.post("/orders", tags=["orders"])
async def place(
    order: PlaceOrder, caller: CallerDep, shop: ShopDep, response: Response
) -> Placement:
    result = await checkout.place_order(shop, caller.user_id, order.confirmation_id)
    response.status_code = 201 if result.status == "placed" else 200
    return result


@router.get("/orders", tags=["orders"])
async def history(caller: CallerDep, shop: ShopDep) -> list[OrderSummary]:
    return await orders.list_orders(shop, caller.user_id)


@router.get("/orders/{order_id}", tags=["orders"])
async def track(
    order_id: Annotated[str, Field(max_length=64)], caller: CallerDep, shop: ShopDep
) -> Tracking:
    return await orders.track_order(shop, caller.user_id, order_id)


@router.post("/orders/{order_id}/cancel", tags=["orders"])
async def cancel(
    order_id: Annotated[str, Field(max_length=64)], caller: CallerDep, shop: ShopDep
) -> OrderView:
    return await orders.cancel_order(shop, caller.user_id, order_id)
