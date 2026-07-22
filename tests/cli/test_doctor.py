from __future__ import annotations

import json
from pathlib import Path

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


def test_doctor_reports_missing_database_without_creating_it(tmp_path: Path) -> None:
    database_path = tmp_path / "not-created.db"

    result = CliRunner().invoke(
        app,
        ["doctor", "--database-url", f"sqlite:///{database_path}"],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["database"]["exists"] is False
    assert payload["database"]["schema_current"] is False
    assert not database_path.exists()


def test_database_migrate_then_doctor_asserts_current_schema(tmp_path: Path) -> None:
    database_path = tmp_path / "doctor.db"
    database_url = f"sqlite:///{database_path}"

    migrate = CliRunner().invoke(
        app,
        ["database", "migrate", "--database-url", database_url],
    )
    result = CliRunner().invoke(
        app,
        [
            "doctor",
            "--database-url",
            database_url,
            "--assert-schema-current",
            "--assert-no-paid-ai",
            "--assert-submit-disabled",
        ],
    )

    assert migrate.exit_code == 0
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["database"]["schema_revision"] == "0001_gate1_schema"
    assert payload["database"]["integrity_check"] == "ok"
