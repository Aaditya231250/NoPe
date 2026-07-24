from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from nope.cli.app import app

pytestmark = pytest.mark.offline


def test_root_help_uses_canonical_product_identity() -> None:
    result = CliRunner().invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "NoPe" in result.stdout
    assert "Networked Opportunity Pipeline Engine" in result.stdout


def test_run_command_executes_complete_offline_fixture(tmp_path: Path) -> None:
    output = tmp_path / "offline-proof"
    result = CliRunner().invoke(
        app,
        ["run", "--mode", "offline_fixture", "--output", str(output)],
    )

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["state_counts"] == {
        "confirmation_captured": 1,
        "rejected_hard": 1,
        "skipped_answer_guardrail": 1,
        "skipped_unknown_required_field": 1,
        "submission_uncertain": 1,
    }
    assert payload["receipt_count"] == 1
    assert payload["real_submission_side_effects"] == 0
    assert (output / "offline-proof.json").is_file()
    assert Path(payload["report_paths"]["html"]).is_file()


def test_run_command_refuses_networked_modes_before_creating_output(tmp_path: Path) -> None:
    output = tmp_path / "forbidden"
    result = CliRunner().invoke(
        app,
        ["run", "--mode", "shadow", "--output", str(output)],
    )

    assert result.exit_code == 2
    assert "only offline_fixture is enabled" in result.output
    assert not output.exists()


def test_run_command_never_overwrites_existing_output(tmp_path: Path) -> None:
    output = tmp_path / "existing"
    output.mkdir()

    result = CliRunner().invoke(app, ["run", "--output", str(output)])

    assert result.exit_code == 2
    assert "already exists" in result.output
