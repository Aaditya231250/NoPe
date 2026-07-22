from __future__ import annotations

from pathlib import Path

import pytest

from nope.config.loader import ConfigurationLoadError, load_settings

pytestmark = pytest.mark.offline


def test_credentials_do_not_activate_side_effects() -> None:
    settings = load_settings(
        environment={
            "AZURE_OPENAI_API_KEY": "present-but-irrelevant",
            "AZURE_OPENAI_ENDPOINT": "https://example.invalid",
        }
    )

    assert settings.model_provider == "mock"
    assert settings.web_provider == "fixture"
    assert settings.submission_enabled is False
    assert settings.external_network_enabled is False
    capabilities = settings.capabilities(run_id="run", release=None, attended=False)
    assert capabilities.paid_ai_allowed is False


@pytest.mark.parametrize(
    "relative_path",
    ["autonomy.example.yaml", "nope_revision_pack/high_throughput_config.example.yaml"],
)
def test_shipped_yaml_shapes_validate(relative_path: str) -> None:
    settings = load_settings(Path(relative_path), environment={})

    assert settings.paid_ai.hard_stop_usd == 40
    assert settings.application.generic_ats_submission_enabled is False
    assert settings.throughput.per_ats_max_concurrency["generic"] == 0


def test_environment_overrides_yaml_only_when_explicit(tmp_path: Path) -> None:
    path = tmp_path / "settings.yaml"
    path.write_text("model_provider: mock\nsubmission_enabled: false\n", encoding="utf-8")

    settings = load_settings(
        path,
        environment={"APP_MODE": "shadow", "EXTERNAL_NETWORK_ENABLED": "true"},
    )

    assert settings.app_mode == "shadow"
    assert settings.external_network_enabled is True
    assert settings.submission_enabled is False


def test_invalid_or_unknown_configuration_fails_closed(tmp_path: Path) -> None:
    path = tmp_path / "unsafe.yaml"
    path.write_text(
        "application:\n  generic_ats_submission_enabled: true\nunknown_section: {}\n",
        encoding="utf-8",
    )

    with pytest.raises(ConfigurationLoadError, match="validation failed"):
        load_settings(path, environment={})


def test_invalid_safety_environment_boolean_is_a_configuration_error() -> None:
    with pytest.raises(ConfigurationLoadError, match="invalid boolean"):
        load_settings(environment={"SUBMISSION_ENABLED": "sometimes"})


def test_budget_order_and_worker_isolation_are_validated(tmp_path: Path) -> None:
    path = tmp_path / "invalid.yaml"
    path.write_text(
        "paid_ai:\n  warning_usd: 39\n  disable_deep_research_usd: 30\n"
        "runtime:\n  browser_context_isolation: false\n",
        encoding="utf-8",
    )

    with pytest.raises(ConfigurationLoadError):
        load_settings(path, environment={})
