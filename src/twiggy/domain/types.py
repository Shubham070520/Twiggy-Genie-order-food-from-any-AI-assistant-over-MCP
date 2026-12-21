"""Fixed vocabularies shared by the dataset, the database and the rules."""

from enum import StrEnum


class City(StrEnum):
    BENGALURU = "Bengaluru"
    CHENNAI = "Chennai"
    DELHI = "Delhi"
    HYDERABAD = "Hyderabad"
    MUMBAI = "Mumbai"
    PUNE = "Pune"


class Diet(StrEnum):
    VEG = "veg"
    JAIN = "jain"
    EGGETARIAN = "eggetarian"
    NONVEG = "nonveg"


class VegType(StrEnum):
    VEG = "veg"
    EGG = "egg"
    NONVEG = "nonveg"


class Allergen(StrEnum):
    """The only allergens the dataset tracks. Others, such as fish, are never tagged."""

    DAIRY = "dairy"
    EGG = "egg"
    GLUTEN = "gluten"
    PEANUT = "peanut"
    SHELLFISH = "shellfish"
    SOY = "soy"
    TREE_NUT = "tree_nut"


class OrderStatus(StrEnum):
    PLACED = "PLACED"
    ACCEPTED = "ACCEPTED"
    PREPARING = "PREPARING"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


class TokenKind(StrEnum):
    WEB = "web"
    MCP = "mcp"
    EVAL = "eval"


class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


MAX_DISH_QUANTITY = 50
