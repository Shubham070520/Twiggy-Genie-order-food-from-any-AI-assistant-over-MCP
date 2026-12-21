"""Shapes shared by every endpoint."""

from typing import Literal

from pydantic import BaseModel


class Health(BaseModel):
    status: Literal["ok", "unavailable"]
    database: Literal["up", "down"]


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: str
