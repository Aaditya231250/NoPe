from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from threading import Lock
from typing import TypeVar

from pydantic import BaseModel

from nope.contracts.gateway import ModelResult, ModelUsage

T = TypeVar("T", bound=BaseModel)


def cache_key(prompt_sha256: str, response_model: type[BaseModel]) -> str:
    model_name = f"{response_model.__module__}.{response_model.__qualname__}"
    material = f"nope-model-cache-v1\0{prompt_sha256}\0{model_name}"
    return hashlib.sha256(material.encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class CachedModelResponse:
    data_json: str
    provider: str
    deployment: str
    response_sha256: str
    usage: ModelUsage


@dataclass(slots=True)
class InMemoryModelCache:
    """Process-local deterministic cache; persistence may implement the same seam later."""

    _records: dict[str, CachedModelResponse] = field(default_factory=dict)
    _lock: Lock = field(default_factory=Lock, init=False, repr=False)

    def get(self, key: str, response_model: type[T]) -> ModelResult[T] | None:
        with self._lock:
            cached = self._records.get(key)
        if cached is None:
            return None
        data = response_model.model_validate_json(cached.data_json)
        return ModelResult[T](
            data=data,
            provider=cached.provider,
            deployment=cached.deployment,
            response_sha256=cached.response_sha256,
            usage=cached.usage,
            cached=True,
        )

    def put[T: BaseModel](self, key: str, result: ModelResult[T]) -> None:
        record = CachedModelResponse(
            data_json=result.data.model_dump_json(),
            provider=result.provider,
            deployment=result.deployment,
            response_sha256=result.response_sha256,
            usage=result.usage,
        )
        with self._lock:
            existing = self._records.get(key)
            if existing is not None and existing != record:
                raise ValueError("model cache key collision produced different content")
            self._records[key] = record
