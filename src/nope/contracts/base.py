from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints

type Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
type Confidence = Annotated[float, Field(ge=0.0, le=1.0)]
type Score = Annotated[float, Field(ge=0.0, le=1.0)]
type PositiveInt = Annotated[int, Field(gt=0)]
type NonNegativeInt = Annotated[int, Field(ge=0)]
type JsonPayload = JsonValue


class ContractModel(BaseModel):
    """Immutable, closed boundary model used between NoPe packages."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        validate_default=True,
    )
