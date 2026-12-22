"""Shapes shared by every endpoint."""

from typing import Literal

from pydantic import BaseModel


class Alive(BaseModel):
    status: Literal["ok"] = "ok"


class Health(BaseModel):
    status: Literal["ok", "unavailable"]
    database: Literal["up", "down"]


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: str
    next_step: str | None = None
