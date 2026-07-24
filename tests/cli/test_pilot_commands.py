from pathlib import Path

import pytest
from typer.testing import CliRunner

from nope.cli.app import app
from nope.cli.pilot import _price

runner = CliRunner()
pytestmark = pytest.mark.offline


def test_pilot_requires_all_irreversible_action_acknowledgements(tmp_path: Path) -> None:
    config = tmp_path / "candidate.yaml"
    config.write_text("{}\n", encoding="utf-8")
    manifest = tmp_path / "manifest.yaml"
    manifest.write_text("version: 1\njobs: []\n", encoding="utf-8")
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4\n")

    result = runner.invoke(
        app,
        [
            "pilot",
            "run",
            "--manifest",
            str(manifest),
            "--config",
            str(config),
            "--resume",
            str(resume),
            "--endpoint",
            "https://example.test/openai/v1/responses",
            "--deployment",
            "model",
            "--output",
            str(tmp_path / "output"),
        ],
    )

    assert result.exit_code == 2
    assert "paid-call, submit, and attended acknowledgements" in result.stderr
    assert not (tmp_path / "output").exists()


def test_pilot_auto_email_verification_requires_gmail_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = tmp_path / "candidate.yaml"
    config.write_text("{}\n", encoding="utf-8")
    manifest = tmp_path / "manifest.yaml"
    manifest.write_text("version: 1\njobs: []\n", encoding="utf-8")
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4\n")
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "fixture-key")

    result = runner.invoke(
        app,
        [
            "pilot",
            "run",
            "--manifest",
            str(manifest),
            "--config",
            str(config),
            "--resume",
            str(resume),
            "--endpoint",
            "https://example.test/openai/v1/responses",
            "--deployment",
            "model",
            "--output",
            str(tmp_path / "output"),
            "--execute-paid-calls",
            "--enable-submit",
            "--attended",
            "--confirmation",
            "SUBMIT EXACTLY 3 PILOT APPLICATIONS",
            "--auto-email-verification",
        ],
    )

    assert result.exit_code == 2
    assert "automatic email verification requires --gmail-token" in result.stderr
    assert not (tmp_path / "output").exists()


@pytest.mark.parametrize("value", ["0", "-1", "NaN", "Infinity"])
def test_pilot_rejects_non_positive_or_non_finite_model_prices(value: str) -> None:
    with pytest.raises(ValueError, match="finite and positive"):
        _price(value)
