from pathlib import Path

import pytest
from typer.testing import CliRunner

from nope.cli.app import app
from nope.cli.shadow import _price

runner = CliRunner()
pytestmark = pytest.mark.offline


def test_shadow_batch_requires_explicit_paid_acknowledgement(tmp_path: Path) -> None:
    config = tmp_path / "candidate.yaml"
    config.write_text("{}\n", encoding="utf-8")
    manifest = tmp_path / "manifest.yaml"
    manifest.write_text(
        """version: 1
jobs:
  - seed_id: one
    ats_kind: greenhouse
    url: https://job-boards.greenhouse.io/acme/jobs/1
    company_name: Acme
    role_title: Software Intern
    location: India
""",
        encoding="utf-8",
    )
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4\n")

    result = runner.invoke(
        app,
        [
            "shadow",
            "batch",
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
    assert "explicit --execute-paid-calls" in result.stderr
    assert not (tmp_path / "output").exists()


@pytest.mark.parametrize("value", ["0", "-1", "NaN", "Infinity"])
def test_shadow_rejects_non_positive_or_non_finite_model_prices(value: str) -> None:
    with pytest.raises(ValueError, match="finite and positive"):
        _price(value)
