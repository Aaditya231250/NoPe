from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from nope.cli.app import app

pytestmark = pytest.mark.offline


def test_safety_readiness_keeps_all_side_effect_capabilities_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "credential-must-not-activate-anything")

    result = CliRunner().invoke(app, ["safety", "readiness"])

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["readiness"]["safe_defaults"] is True
    assert payload["capabilities"]["external_network_allowed"] is False
    assert payload["capabilities"]["paid_ai_allowed"] is False
    assert payload["capabilities"]["submission_allowed"] is False
    assert payload["safety"] == {
        "app_mode": "offline_fixture",
        "external_network_enabled": False,
        "model_provider": "mock",
        "submission_enabled": False,
        "web_provider": "fixture",
    }
    assert "credential-must-not-activate-anything" not in result.stdout


def test_safety_readiness_reports_only_contact_completeness_not_pii(tmp_path: Path) -> None:
    private_email = "private-candidate@example.invalid"
    config = tmp_path / "private-config.yaml"
    config.write_text(
        "candidate:\n"
        "  legal_name: Private Candidate Name\n"
        f"  email: {private_email}\n"
        "  phone: '+91-private-phone'\n",
        encoding="utf-8",
    )

    result = CliRunner().invoke(
        app,
        ["safety", "readiness", "--config", str(config)],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["readiness"]["candidate_contact_complete"] is True
    assert private_email not in result.stdout
    assert "Private Candidate Name" not in result.stdout
    assert "+91-private-phone" not in result.stdout
    assert str(config) not in result.stdout


def test_new_local_workflow_help_has_no_activation_or_execution_flags() -> None:
    runner = CliRunner()
    output = "\n".join(
        runner.invoke(app, command).stdout
        for command in (["candidate", "--help"], ["discovery", "--help"], ["safety", "--help"])
    )

    for forbidden in (
        "--enable-paid-ai",
        "--enable-submit",
        "--enable-external-network",
        "--mode pilot",
        "--mode live",
    ):
        assert forbidden not in output
