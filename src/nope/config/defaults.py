from __future__ import annotations

import os
from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict

DEFAULT_APP_MODE = "offline_fixture"
DEFAULT_MODEL_PROVIDER = "mock"
DEFAULT_WEB_PROVIDER = "fixture"
DEFAULT_SUBMISSION_ENABLED = False
DEFAULT_EXTERNAL_NETWORK_ENABLED = False


def _strict_bool(value: str | None, *, default: bool) -> bool:
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"invalid boolean configuration value: {value!r}")


class ResolvedSafetySettings(BaseModel):
    """The five independently resolved safety controls."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    app_mode: str = DEFAULT_APP_MODE
    model_provider: str = DEFAULT_MODEL_PROVIDER
    web_provider: str = DEFAULT_WEB_PROVIDER
    submission_enabled: bool = DEFAULT_SUBMISSION_ENABLED
    external_network_enabled: bool = DEFAULT_EXTERNAL_NETWORK_ENABLED

    @classmethod
    def from_environment(cls) -> ResolvedSafetySettings:
        return cls.from_mapping(os.environ)

    @classmethod
    def from_mapping(cls, environment: Mapping[str, str]) -> ResolvedSafetySettings:
        return cls(
            app_mode=environment.get("APP_MODE", DEFAULT_APP_MODE),
            model_provider=environment.get("MODEL_PROVIDER", DEFAULT_MODEL_PROVIDER),
            web_provider=environment.get("WEB_PROVIDER", DEFAULT_WEB_PROVIDER),
            submission_enabled=_strict_bool(
                environment.get("SUBMISSION_ENABLED"), default=DEFAULT_SUBMISSION_ENABLED
            ),
            external_network_enabled=_strict_bool(
                environment.get("EXTERNAL_NETWORK_ENABLED"),
                default=DEFAULT_EXTERNAL_NETWORK_ENABLED,
            ),
        )
