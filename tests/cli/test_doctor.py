from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from nope.cli.app import app

pytestmark = pytest.mark.offline


def test_doctor_accepts_safe_defaults() -> None:
    result = CliRunner().invoke(
        app,
        ["doctor", "--assert-no-paid-ai", "--assert-submit-disabled"],
    )

    assert result.exit_code == 0
    assert json.loads(result.stdout)["submission_enabled"] is False


def test_doctor_rejects_paid_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MODEL_PROVIDER", "azure")

    result = CliRunner().invoke(app, ["doctor", "--assert-no-paid-ai"])

    assert result.exit_code == 1
    assert "MODEL_PROVIDER must resolve to mock" in result.stderr


def test_doctor_rejects_enabled_submission(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUBMISSION_ENABLED", "true")

    result = CliRunner().invoke(app, ["doctor", "--assert-submit-disabled"])

    assert result.exit_code == 1
    assert "SUBMISSION_ENABLED must resolve to false" in result.stderr
