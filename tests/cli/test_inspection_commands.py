from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from nope.cli.app import app
from nope.contracts.enums import ReleaseState
from nope.contracts.releases import ReleaseHashes, RunRelease
from nope.persistence.engine import create_sqlite_engine
from nope.persistence.uow import UnitOfWork

pytestmark = pytest.mark.offline
HASH = "a" * 64


def test_ledger_and_release_inspection_do_not_create_missing_database(
    tmp_path: Path,
) -> None:
    missing = tmp_path / "must-not-exist.db"
    url = f"sqlite:///{missing}"
    runner = CliRunner()

    ledger_result = runner.invoke(app, ["ledger", "inspect", "--database-url", url])
    release_result = runner.invoke(app, ["release", "status", "--database-url", url])

    assert ledger_result.exit_code == 1
    assert release_result.exit_code == 1
    assert not missing.exists()
    assert str(missing) not in ledger_result.stdout + ledger_result.stderr
    assert str(missing) not in release_result.stdout + release_result.stderr


def test_ledger_inspection_is_aggregate_only_and_deterministic(tmp_path: Path) -> None:
    database = tmp_path / "ledger.db"
    url = f"sqlite:///{database}"
    runner = CliRunner()
    migration = runner.invoke(app, ["database", "migrate", "--database-url", url])
    assert migration.exit_code == 0

    first = runner.invoke(app, ["ledger", "inspect", "--database-url", url])
    second = runner.invoke(app, ["ledger", "inspect", "--database-url", url])

    assert first.exit_code == 0
    assert first.stdout == second.stdout
    payload = json.loads(first.stdout)
    assert payload == {
        "database": {
            "integrity_check": "ok",
            "schema_revision": "0001_gate1_schema",
        },
        "model_cost_microusd": 0,
        "pending_submission_recovery": [],
        "state_counts": {},
        "submission_receipt_count": 0,
    }
    assert str(database) not in first.stdout


def test_release_status_excludes_private_artifact_paths(tmp_path: Path) -> None:
    database = tmp_path / "release.db"
    url = f"sqlite:///{database}"
    runner = CliRunner()
    assert (
        runner.invoke(app, ["database", "migrate", "--database-url", url]).exit_code == 0
    )
    engine = create_sqlite_engine(url)
    try:
        release = RunRelease(
            release_id="release-1",
            version=1,
            state=ReleaseState.POLICY_FROZEN,
            hashes=ReleaseHashes(
                config_sha256=HASH,
                dossier_sha256=HASH,
                resume_sha256=HASH,
                prompts_sha256=HASH,
                code_contract_sha256=HASH,
            ),
            release_sha256="b" * 64,
            frozen_at=datetime(2026, 7, 22, tzinfo=UTC),
        )
        with UnitOfWork(engine) as ledger:
            ledger.insert_release(
                release,
                artifact_paths=("/private/candidate/Alex/resume.pdf",),
            )
    finally:
        engine.dispose()

    result = runner.invoke(app, ["release", "status", "--database-url", url])

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["release"]["release_id"] == "release-1"
    assert payload["release"]["state"] == "policy_frozen"
    assert payload["gate_history"] == []
    assert "/private" not in result.stdout
    assert "Alex" not in result.stdout
