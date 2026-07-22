from __future__ import annotations

import pytest

from nope.config.defaults import ResolvedSafetySettings

pytestmark = pytest.mark.offline


def test_defaults_are_fully_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "APP_MODE",
        "MODEL_PROVIDER",
        "WEB_PROVIDER",
        "SUBMISSION_ENABLED",
        "EXTERNAL_NETWORK_ENABLED",
    ):
        monkeypatch.delenv(key, raising=False)

    settings = ResolvedSafetySettings.from_environment()

    assert settings.app_mode == "offline_fixture"
    assert settings.model_provider == "mock"
    assert settings.web_provider == "fixture"
    assert settings.submission_enabled is False
    assert settings.external_network_enabled is False


def test_invalid_boolean_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUBMISSION_ENABLED", "perhaps")

    with pytest.raises(ValueError, match="invalid boolean"):
        ResolvedSafetySettings.from_environment()

