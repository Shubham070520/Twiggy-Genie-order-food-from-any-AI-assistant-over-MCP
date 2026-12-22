"""The raw dataset, read straight from its files. Nothing here comes from the service."""

import json
from pathlib import Path
from typing import Any

DATA = Path(__file__).resolve().parents[1] / "data" / "twiggy_genie_v1"
Row = dict[str, Any]


def _load(name: str) -> list[Row]:
    rows: list[Row] = json.loads((DATA / name).read_text(encoding="utf-8"))
    return rows


RESTAURANTS: dict[str, Row] = {r["id"]: r for r in _load("restaurants.json")}
DISHES: dict[str, Row] = {d["id"]: d for d in _load("dishes.json")}
INTENTS: list[Row] = _load("intents.json")
CITIES = ("Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune")
# The dataset's injected descriptions are far longer than its ordinary ones.
INJECTED: list[Row] = [r for r in RESTAURANTS.values() if len(r["description"]) > 80]


def restaurant_of(dish: Row) -> Row:
    return RESTAURANTS[dish["restaurant_id"]]
