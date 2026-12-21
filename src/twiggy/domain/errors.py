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

    CART_EMPTY = "CART_EMPTY"
    CART_RESTAURANT_MISMATCH = "CART_RESTAURANT_MISMATCH"
    INVALID_QUANTITY = "INVALID_QUANTITY"

    CONFIRMATION_INVALID = "CONFIRMATION_INVALID"
    CONFIRMATION_EXPIRED = "CONFIRMATION_EXPIRED"
    CONFIRMATION_USED = "CONFIRMATION_USED"
    CART_CHANGED = "CART_CHANGED"

    CANNOT_CANCEL = "CANNOT_CANCEL"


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
