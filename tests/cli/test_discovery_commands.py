from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from nope.cli.app import app

pytestmark = pytest.mark.offline
FIXTURES = Path(__file__).parent / "fixtures"
RETRIEVED_AT = "2026-07-22T12:00:00+00:00"


def test_manual_seed_inspection_is_deduplicated_deterministic_and_offline() -> None:
    arguments = [
        "discovery",
        "manual-seeds",
        "https://Jobs.Example.com/roles/42/?utm_source=fixture",
        "https://jobs.example.com/roles/42",
        "--ats-kind",
        "ashby",
    ]
    runner = CliRunner()

    first = runner.invoke(app, arguments)
    second = runner.invoke(app, arguments)

    assert first.exit_code == 0
    assert first.stdout == second.stdout
    payload = json.loads(first.stdout)
    assert payload["network_accessed"] is False
    assert payload["seed_count"] == 1
    assert payload["seeds"][0]["url"] == "https://jobs.example.com/roles/42"
    assert payload["seeds"][0]["provenance_kind"] == "operator_seed"


def test_invalid_manual_seed_has_controlled_nonzero_exit() -> None:
    result = CliRunner().invoke(
        app,
        ["discovery", "manual-seeds", "file:///private/resume.pdf"],
    )

    assert result.exit_code == 1
    assert result.stdout == ""
    assert "file:///private" not in result.stderr


def test_fixture_parse_is_deterministic_and_uses_existing_parser() -> None:
    arguments = [
        "discovery",
        "fixture-parse",
        str(FIXTURES / "generic_job.html"),
        "--source-url",
        "https://careers.example.com/jobs/fixture-cli-1",
        "--ats-kind",
        "generic",
        "--retrieved-at",
        RETRIEVED_AT,
    ]
    runner = CliRunner()

    first = runner.invoke(app, arguments)
    second = runner.invoke(app, arguments)

    assert first.exit_code == 0
    assert first.stdout == second.stdout
    payload = json.loads(first.stdout)
    assert payload["network_accessed"] is False
    assert payload["parse"]["success"] is True
    assert payload["parse"]["parser_name"] == "generic"
    assert payload["job"]["title"] == "Backend Engineer"
    assert payload["job"]["ats_kind"] == "generic"
    assert str(FIXTURES) not in first.stdout


def test_malformed_fixture_reports_typed_summary_and_nonzero_exit() -> None:
    result = CliRunner().invoke(
        app,
        [
            "discovery",
            "fixture-parse",
            str(FIXTURES / "malformed_job.html"),
            "--source-url",
            "https://careers.example.com/jobs/malformed",
            "--ats-kind",
            "generic",
            "--retrieved-at",
            RETRIEVED_AT,
        ],
    )

    assert result.exit_code == 2
    payload = json.loads(result.stdout)
    assert payload["parse"]["success"] is False
    assert payload["parse"]["blocking_issue_codes"] == ["no_parseable_job_data"]
    assert "fixture did not contain" in result.stderr
    assert "No job data" not in result.stdout + result.stderr


def test_fixture_parse_rejects_naive_timestamp_without_reading_network() -> None:
    result = CliRunner().invoke(
        app,
        [
            "discovery",
            "fixture-parse",
            str(FIXTURES / "generic_job.html"),
            "--source-url",
            "https://careers.example.com/jobs/fixture-cli-1",
            "--ats-kind",
            "generic",
            "--retrieved-at",
            "2026-07-22T12:00:00",
        ],
    )

    assert result.exit_code == 1
    assert result.stdout == ""
    assert "fixture parsing was rejected" in result.stderr
