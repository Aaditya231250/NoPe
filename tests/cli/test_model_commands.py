from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from nope.cli.app import app

pytestmark = pytest.mark.offline


def _arguments(config: Path) -> list[str]:
    return [
        "model",
        "smoke",
        "--endpoint",
        "https://models.example.test/openai/v1/responses",
        "--deployment",
        "private-deployment",
        "--config",
        str(config),
    ]


def test_model_smoke_requires_explicit_paid_acknowledgement(tmp_path: Path) -> None:
    config = tmp_path / "shadow.yaml"
    config.write_text("app_mode: shadow\n", encoding="utf-8")

    result = CliRunner().invoke(app, _arguments(config))

    assert result.exit_code == 2
    assert "explicit --execute-paid-call" in result.stderr


def test_model_smoke_requires_key_without_echoing_inputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = tmp_path / "shadow.yaml"
    config.write_text("app_mode: shadow\n", encoding="utf-8")
    monkeypatch.delenv("AZURE_OPENAI_API_KEY", raising=False)

    result = CliRunner().invoke(app, [*_arguments(config), "--execute-paid-call"])

    assert result.exit_code == 2
    assert "AZURE_OPENAI_API_KEY is not set" in result.stderr
    assert "private-deployment" not in result.stderr
    assert "models.example.test" not in result.stderr


def test_model_smoke_rejects_safe_default_config_before_network(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = tmp_path / "offline.yaml"
    config.write_text("{}\n", encoding="utf-8")
    private_key = "private-key-must-never-be-printed"
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", private_key)

    result = CliRunner().invoke(app, [*_arguments(config), "--execute-paid-call"])

    assert result.exit_code == 2
    assert "requires shadow/azure/fixture/network-enabled/submit-disabled" in result.stderr
    assert private_key not in result.stderr
