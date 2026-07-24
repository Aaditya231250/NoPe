from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from nope.contracts.enums import ReleaseState
from nope.contracts.releases import ReleaseHashes, RunRelease
from nope.persistence.engine import create_sqlite_engine, migrate_database
from nope.persistence.uow import UnitOfWork
from nope.runtime.pilot_batch import PilotBatchManifest, begin_pilot_release

pytestmark = pytest.mark.offline
HASH = "a" * 64


def _manifest(path: Path, scenarios: tuple[str, str, str]) -> Path:
    jobs = []
    for index, scenario in enumerate(scenarios, start=1):
        jobs.append(
            f"""  - seed_id: job-{index}
    ats_kind: greenhouse
    url: https://job-boards.greenhouse.io/acme/jobs/{index}
    company_name: Acme
    role_title: Software Engineer
    location: India
    scenario: {scenario}
"""
        )
    path.write_text("version: 1\njobs:\n" + "".join(jobs), encoding="utf-8")
    return path


def test_pilot_manifest_requires_exactly_three_named_scenarios(tmp_path: Path) -> None:
    valid = PilotBatchManifest.load(
        _manifest(
            tmp_path / "valid.yaml",
            (
                "standard_form",
                "custom_free_text",
                "sponsorship_location_demographic",
            ),
        )
    )
    assert len(valid.jobs) == 3

    with pytest.raises(ValidationError, match="mandatory scenario"):
        PilotBatchManifest.load(
            _manifest(
                tmp_path / "invalid.yaml",
                ("standard_form", "standard_form", "custom_free_text"),
            )
        )


def test_begin_pilot_release_persists_both_required_edges(tmp_path: Path) -> None:
    database_url = f"sqlite:///{tmp_path / 'pilot.db'}"
    migrate_database(database_url)
    ledger_engine = create_sqlite_engine(database_url)
    draft = RunRelease(
        release_id="pilot-release",
        version=101,
        state=ReleaseState.DRAFT,
        hashes=ReleaseHashes(
            config_sha256=HASH,
            dossier_sha256=HASH,
            resume_sha256=HASH,
            prompts_sha256=HASH,
            code_contract_sha256=HASH,
        ),
        release_sha256="b" * 64,
    )

    try:
        started = begin_pilot_release(ledger_engine, draft)

        assert started.state is ReleaseState.PILOT_IN_PROGRESS
        assert started.frozen_at is not None
        with UnitOfWork(ledger_engine) as ledger:
            assert ledger.get_release(draft.release_id).state is ReleaseState.PILOT_IN_PROGRESS
    finally:
        ledger_engine.dispose()
