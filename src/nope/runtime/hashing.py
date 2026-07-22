from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Set
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from pydantic import BaseModel

from nope.contracts.base import Sha256


def _normalized(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return _normalized(value.model_dump(mode="python"))
    if isinstance(value, Mapping):
        return {str(key): _normalized(item) for key, item in value.items()}
    if isinstance(value, Set) and not isinstance(value, (str, bytes)):
        normalized_items = (_normalized(item) for item in value)
        return sorted(normalized_items, key=_canonical_json_text)
    if isinstance(value, (list, tuple)):
        return [_normalized(item) for item in value]
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    raise TypeError(f"unsupported canonical hash value: {type(value).__qualname__}")


def _canonical_json_text(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    )


def canonical_json_bytes(value: Any) -> bytes:
    """Serialize a contract value without whitespace or unordered-container instability."""

    return _canonical_json_text(_normalized(value)).encode("utf-8")


def sha256_contract(value: Any) -> Sha256:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()
