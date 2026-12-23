from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict

T = TypeVar("T")


class DTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(DTO, Generic[T]):
    """Unified list format (M5): empty list is items=[], never 404 or {"message": ...}."""

    items: list[T]
    total: int
    limit: int
    offset: int


class MessageOut(DTO):
    message: str


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: str
    details: object | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody
