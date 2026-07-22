from __future__ import annotations

from typing import Protocol, TypeVar

from pydantic import BaseModel

from nope.contracts.gateway import ModelRequest, ModelResult

T = TypeVar("T", bound=BaseModel)


class ModelGateway(Protocol):
    async def generate_structured(
        self,
        request: ModelRequest,
        response_model: type[T],
    ) -> ModelResult[T]: ...

