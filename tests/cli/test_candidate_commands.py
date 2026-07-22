from __future__ import annotations

import json
import stat
from pathlib import Path

import pytest
from typer.testing import CliRunner

from nope.cli.app import app

pytestmark = pytest.mark.offline
FIXTURES = Path(__file__).parent / "fixtures"


def test_resume_import_is_deterministic_and_stdout_has_no_path_or_pii(
    tmp_path: Path,
) -> None:
    private_name = "Private Candidate Alex"
    resume = tmp_path / f"{private_name}.pdf"
    resume.write_bytes((FIXTURES / "synthetic_resume.bin").read_bytes())
    runner = CliRunner()

    first = runner.invoke(app, ["candidate", "import-resume", str(resume)])
    second = runner.invoke(app, ["candidate", "import-resume", str(resume)])

    assert first.exit_code == 0
    assert first.stdout == second.stdout
    payload = json.loads(first.stdout)
    assert set(payload) == {
        "artifact_kind",
        "private_artifact_written",
        "resume_sha256",
        "size_bytes",
    }
    assert private_name not in first.stdout
    assert str(resume) not in first.stdout
    assert "Synthetic CLI fixture" not in first.stdout


def test_resume_private_artifact_is_0600_and_never_overwritten(tmp_path: Path) -> None:
    resume = FIXTURES / "synthetic_resume.bin"
    artifact_path = tmp_path / "resume.private.json"
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "candidate",
            "import-resume",
            str(resume),
            "--private-artifact",
            str(artifact_path),
        ],
    )

    assert result.exit_code == 0
    assert stat.S_IMODE(artifact_path.stat().st_mode) == 0o600
    private_payload = json.loads(artifact_path.read_text(encoding="utf-8"))
    assert private_payload["artifact"]["absolute_path"] == str(resume.resolve())
    original = artifact_path.read_bytes()

    repeated = runner.invoke(
        app,
        [
            "candidate",
            "import-resume",
            str(resume),
            "--private-artifact",
            str(artifact_path),
        ],
    )
    assert repeated.exit_code == 1
    assert artifact_path.read_bytes() == original
    assert str(artifact_path) not in repeated.stdout
    assert str(artifact_path) not in repeated.stderr


def test_malformed_resume_fails_without_echoing_its_path() -> None:
    source = FIXTURES / "not_a_resume.bin"
    result = CliRunner().invoke(app, ["candidate", "import-resume", str(source)])

    assert result.exit_code == 1
    assert result.stdout == ""
    assert str(source) not in result.stderr
    assert "resume import was rejected" in result.stderr


def test_calibration_status_forces_q59_unresolved_and_never_prints_answers() -> None:
    completed = FIXTURES / "calibration_completed.md"
    catalog = FIXTURES / "calibration_catalog.md"
    arguments = [
        "candidate",
        "calibration-status",
        str(completed),
        "--catalog",
        str(catalog),
    ]
    runner = CliRunner()

    first = runner.invoke(app, arguments)
    second = runner.invoke(app, arguments)

    assert first.exit_code == 0
    assert first.stdout == second.stdout
    payload = json.loads(first.stdout)
    assert payload["confirmed_for_pilot"] is False
    assert payload["unresolved_question_ids"] == [2, 59]
    assert payload["question_ids_by_status"]["unresolved"] == [59]
    assert payload["question_ids_by_status"]["confirm_required"] == [2]
    assert payload["status_counts"] == {
        "confirm_before_pilot": 0,
        "confirm_required": 1,
        "unresolved": 1,
        "unverified_input": 1,
    }
    assert len(payload["source_sha256"]) == 64
    assert len(payload["catalog_sha256"]) == 64
    for private_text in (
        "Private Fixture Person",
        "private synthetic metric",
        "mismatched response",
        "Preferred public display name",
        str(completed),
        str(catalog),
    ):
        assert private_text not in first.stdout


def test_malformed_questionnaire_has_controlled_nonzero_exit(tmp_path: Path) -> None:
    malformed = tmp_path / "private-malformed.md"
    malformed.write_bytes(b"\xff\xfeprivate answer")
    result = CliRunner().invoke(
        app,
        [
            "candidate",
            "calibration-status",
            str(malformed),
            "--catalog",
            str(FIXTURES / "calibration_catalog.md"),
        ],
    )

    assert result.exit_code == 1
    assert result.stdout == ""
    assert "private" not in result.stderr
    assert "calibration inspection was rejected" in result.stderr
