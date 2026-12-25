"""Business failures, shared by REST and MCP so both report the same thing."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class ErrorCode(StrEnum):
    ALLERGEN_CONFLICT = "ALLERGEN_CONFLICT"
    DIET_CONFLICT = "DIET_CONFLICT"

    RESTAURANT_CLOSED = "RESTAURANT_CLOSED"
    NOT_FOUND = "NOT_FOUND"
    OUT_OF_AREA = "OUT_OF_AREA"

    PROFILE_REQUIRED = "PROFILE_REQUIRED"
    EMAIL_TAKEN = "EMAIL_TAKEN"
    INVALID_LOGIN = "INVALID_LOGIN"

    CART_EMPTY = "CART_EMPTY"
    CART_RESTAURANT_MISMATCH = "CART_RESTAURANT_MISMATCH"
    INVALID_QUANTITY = "INVALID_QUANTITY"

    CONFIRMATION_INVALID = "CONFIRMATION_INVALID"
    CONFIRMATION_EXPIRED = "CONFIRMATION_EXPIRED"
    CONFIRMATION_USED = "CONFIRMATION_USED"
    CART_CHANGED = "CART_CHANGED"

    CANNOT_CANCEL = "CANNOT_CANCEL"

    GROUP_CLOSED = "GROUP_CLOSED"
    GROUP_FULL = "GROUP_FULL"
    GROUP_NEEDS_RESTAURANT = "GROUP_NEEDS_RESTAURANT"
    JOIN_FIRST = "JOIN_FIRST"


class Problem(BaseModel):
    """What went wrong and what to do next, in words a model can pass on to a person."""

    model_config = ConfigDict(frozen=True)

    code: ErrorCode
    message: str
    next_step: str


class DomainError(Exception):
    def __init__(self, problem: Problem) -> None:
        super().__init__(f"{problem.code}: {problem.message}")
        self.problem = problem


def dish_not_found() -> Problem:
    # The id is not repeated, because it is unchecked input.
    return Problem(
        code=ErrorCode.NOT_FOUND,
        message="There is no dish with that id.",
        next_step="Search again and use a dish id from the results.",
    )


def restaurant_not_found() -> Problem:
    return Problem(
        code=ErrorCode.NOT_FOUND,
        message="There is no restaurant with that id.",
        next_step="Search again and use a restaurant id from the results.",
    )


def not_in_cart() -> Problem:
    return Problem(
        code=ErrorCode.NOT_FOUND,
        message="That dish is not in the cart.",
        next_step="View the cart to see its dish ids, or add the dish first.",
    )


def profile_required() -> Problem:
    return Problem(
        code=ErrorCode.PROFILE_REQUIRED,
        message="This account has no delivery city, diet or allergens saved yet.",
        next_step="Ask the user to complete their profile in the Twiggy web app.",
    )


def restaurant_closed(name: str) -> Problem:
    return Problem(
        code=ErrorCode.RESTAURANT_CLOSED,
        message=f"{name} is closed and cannot take orders.",
        next_step="Choose a dish from an open restaurant.",
    )


def out_of_area(name: str, restaurant_city: str, user_city: str) -> Problem:
    return Problem(
        code=ErrorCode.OUT_OF_AREA,
        message=f"{name} is in {restaurant_city} and does not deliver to {user_city}.",
        next_step=f"Search for restaurants in {user_city}. "
        "If the cart holds dishes from another city, clear it or replace it.",
    )


def restaurant_mismatch(current: str) -> Problem:
    return Problem(
        code=ErrorCode.CART_RESTAURANT_MISMATCH,
        message=f"The cart holds dishes from {current}, and an order can use only one restaurant.",
        next_step="Ask the user whether to replace the cart. If they agree, add the dish again "
        "with replace_cart set to true.",
    )


def invalid_quantity(message: str) -> Problem:
    return Problem(
        code=ErrorCode.INVALID_QUANTITY,
        message=message,
        next_step="Ask the user for a quantity within the limit.",
    )


def cart_empty() -> Problem:
    return Problem(
        code=ErrorCode.CART_EMPTY,
        message="The cart is empty.",
        next_step="Add a dish before previewing the order.",
    )


_PREVIEW_AGAIN = "Preview the order again, show it to the user and wait for their yes."


def confirmation_invalid() -> Problem:
    # The same for unknown, replaced and other users' ids, so nothing is revealed.
    return Problem(
        code=ErrorCode.CONFIRMATION_INVALID,
        message="That confirmation id is not valid. No order was placed.",
        next_step=_PREVIEW_AGAIN,
    )


def confirmation_expired() -> Problem:
    return Problem(
        code=ErrorCode.CONFIRMATION_EXPIRED,
        message="That confirmation has expired. No order was placed.",
        next_step=_PREVIEW_AGAIN,
    )


def confirmation_used(order_id: str | None) -> Problem:
    if order_id:
        return Problem(
            code=ErrorCode.CONFIRMATION_USED,
            message=f"This confirmation already placed order {order_id}. It was not ordered again.",
            next_step="Track that order instead of placing it again.",
        )
    return Problem(
        code=ErrorCode.CONFIRMATION_USED,
        message="This was the first of two confirmations and did not place an order by itself.",
        next_step="Ask the user again, then use the second confirmation id. "
        "If you no longer have it, preview the order again.",
    )


def cart_changed() -> Problem:
    return Problem(
        code=ErrorCode.CART_CHANGED,
        message="The cart, a price or the address changed after the preview. No order was placed.",
        next_step=_PREVIEW_AGAIN,
    )


def order_not_found() -> Problem:
    return Problem(
        code=ErrorCode.NOT_FOUND,
        message="No such order was found for this user.",
        next_step="Track without an order id to see the latest order, or place one first.",
    )


def conversation_not_found() -> Problem:
    return Problem(
        code=ErrorCode.NOT_FOUND,
        message="No such conversation was found for this user.",
        next_step="Start a new conversation by leaving out conversation_id.",
    )


def group_not_found() -> Problem:
    return Problem(
        code=ErrorCode.NOT_FOUND,
        message="This group order link is not valid.",
        next_step="Ask the person who shared it for a new link.",
    )


def group_closed() -> Problem:
    return Problem(
        code=ErrorCode.GROUP_CLOSED,
        message="This group order is closed, so it can no longer be changed.",
        next_step="Ask the person who shared it for a new link.",
    )


def group_full(limit: int) -> Problem:
    return Problem(
        code=ErrorCode.GROUP_FULL,
        message=f"This group order already has {limit} guests.",
        next_step="Ask someone in the group to add your dish.",
    )


def join_first() -> Problem:
    return Problem(
        code=ErrorCode.JOIN_FIRST,
        message="Join this group order before changing it.",
        next_step="Give your name, diet and allergies first.",
    )


def group_needs_restaurant() -> Problem:
    return Problem(
        code=ErrorCode.GROUP_NEEDS_RESTAURANT,
        message="The host has not chosen a restaurant yet.",
        next_step="Wait until the host adds a first dish.",
    )


def not_yours() -> Problem:
    return Problem(
        code=ErrorCode.NOT_FOUND,
        message="You have not added that dish.",
        next_step="You can only take back dishes you added yourself.",
    )


def cannot_cancel(status: str) -> Problem:
    if status == "CANCELLED":
        return Problem(
            code=ErrorCode.CANNOT_CANCEL,
            message="This order is already cancelled.",
            next_step="Nothing more is needed.",
        )
    return Problem(
        code=ErrorCode.CANNOT_CANCEL,
        message=f"This order can no longer be cancelled. Its status is {status}.",
        next_step="Tell the user. Orders can be cancelled only before preparation starts.",
    )
