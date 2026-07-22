from __future__ import annotations

import os
from collections.abc import Mapping
from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from nope.config.defaults import _strict_bool
from nope.config.settings import NoPeSettings

SAFETY_ENVIRONMENT_KEYS = {
    "APP_MODE": "app_mode",
    "MODEL_PROVIDER": "model_provider",
    "WEB_PROVIDER": "web_provider",
    "SUBMISSION_ENABLED": "submission_enabled",
    "EXTERNAL_NETWORK_ENABLED": "external_network_enabled",
}


class ConfigurationLoadError(ValueError):
    """Raised for unreadable, malformed, or schema-invalid configuration."""


def _merge(base: dict[str, Any], updates: Mapping[str, Any]) -> dict[str, Any]:
    merged = deepcopy(base)
    for key, value in updates.items():
        if isinstance(value, Mapping) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = deepcopy(value)
    return merged


def _read_yaml(path: Path) -> dict[str, Any]:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as error:
        raise ConfigurationLoadError(f"could not load configuration {path}: {error}") from error
    if raw is None:
        return {}
    if not isinstance(raw, dict) or not all(isinstance(key, str) for key in raw):
        raise ConfigurationLoadError("configuration root must be a string-keyed mapping")
    return raw


def load_settings(
    path: Path | str | None = None,
    *,
    environment: Mapping[str, str] | None = None,
    cli_overrides: Mapping[str, Any] | None = None,
) -> NoPeSettings:
    """Load defaults < YAML < explicit safety environment < CLI overrides."""

    values = _read_yaml(Path(path)) if path is not None else {}
    resolved_environment = os.environ if environment is None else environment
    try:
        for environment_key, setting_key in SAFETY_ENVIRONMENT_KEYS.items():
            if environment_key not in resolved_environment:
                continue
            raw = resolved_environment[environment_key]
            values[setting_key] = (
                _strict_bool(raw, default=False)
                if setting_key in {"submission_enabled", "external_network_enabled"}
                else raw
            )
        if cli_overrides:
            values = _merge(values, cli_overrides)
        return NoPeSettings.model_validate(values)
    except (ValidationError, ValueError) as error:
        raise ConfigurationLoadError(f"configuration validation failed: {error}") from error
