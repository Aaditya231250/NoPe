from __future__ import annotations

import hashlib
import json

from pydantic import BaseModel, ValidationError

from nope.contracts.gateway import ModelRequest
from nope.providers.errors import GatewayRequestError, ModelOutputValidationError


def validate_model_request(request: ModelRequest) -> None:
    actual_hash = hashlib.sha256(request.prompt.encode()).hexdigest()
    if actual_hash != request.prompt_sha256:
        raise GatewayRequestError("prompt_sha256 does not match the exact prompt")
    if request.capabilities.run_id != request.run_id:
        raise GatewayRequestError("request run_id does not match its capability token")


def validate_structured_output[T: BaseModel](payload: object, response_model: type[T]) -> T:
    try:
        # Provider payloads arrive over a JSON wire. Validate in Pydantic's JSON
        # mode so JSON arrays can populate immutable tuple contracts while strict
        # scalar coercion and the closed schema remain enforced.
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        return response_model.model_validate_json(encoded)
    except (TypeError, ValueError) as error:
        raise ModelOutputValidationError(
            f"model output failed {response_model.__name__}: "
            f"{error.error_count() if isinstance(error, ValidationError) else 1} "
            "validation error(s)"
        ) from error


def content_hash(data: BaseModel) -> str:
    canonical = json.dumps(
        data.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def approximate_tokens(value: str) -> int:
    return len(value.split())
