from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy import Engine

from nope.contracts.enums import ApplicationState, ReleaseState, RuntimeMode
from nope.contracts.releases import ReleaseHashes, RunRelease
from nope.persistence.engine import create_sqlite_engine, migrate_database
from nope.persistence.models import ApplicationRecord, RunRecord
from nope.persistence.schema_v1 import companies, jobs
from nope.persistence.uow import UnitOfWork

NOW = datetime(2026, 7, 22, 9, 30, tzinfo=UTC)
SHA_A = "a" * 64
SHA_B = "b" * 64
SHA_C = "c" * 64


@pytest.fixture
def ledger_engine(tmp_path: Path) -> Iterator[Engine]:
    path = tmp_path / "ledger.db"
    url = f"sqlite:///{path}"
    migrate_database(url)
    engine = create_sqlite_engine(url)
    yield engine
    engine.dispose()


def seed_reference_rows(engine: Engine, *, job_count: int = 1) -> None:
    release = RunRelease(
        release_id="release-1",
        version=1,
        state=ReleaseState.POLICY_FROZEN,
        hashes=ReleaseHashes(
            config_sha256=SHA_A,
            dossier_sha256=SHA_A,
            resume_sha256=SHA_A,
            prompts_sha256=SHA_A,
            code_contract_sha256=SHA_A,
        ),
        release_sha256=SHA_B,
        frozen_at=NOW,
    )
    with UnitOfWork(engine) as ledger:
        ledger.insert_release(release)
        ledger.insert_run(
            RunRecord(
                run_id="run-1",
                mode=RuntimeMode.OFFLINE_FIXTURE,
                release_id=release.release_id,
                started_at=NOW,
                settings_sha256=SHA_C,
                process_id=123,
            )
        )
        ledger.connection.execute(
            sa.insert(companies).values(
                company_id="company-1",
                canonical_name="Fixture Co",
                normalized_name="fixture co",
                canonical_domain="example.test",
                metadata_json={},
                created_at=NOW,
                updated_at=NOW,
            )
        )
        for index in range(1, job_count + 1):
            ledger.connection.execute(
                sa.insert(jobs).values(
                    job_id=f"job-{index}",
                    company_id="company-1",
                    fingerprint=f"{index:064x}",
                    opportunity_kind="job",
                    ats_kind="ashby",
                    source_external_id=f"external-{index}",
                    canonical_url=f"https://example.test/jobs/{index}",
                    application_url=f"https://example.test/apply/{index}",
                    title="Software Engineer",
                    role_family="software_engineering",
                    level="entry",
                    employment_type="full_time",
                    canonical_payload={},
                    parser_confidence=1.0,
                    first_seen_at=NOW,
                    last_seen_at=NOW,
                )
            )


@pytest.fixture
def seeded_ledger_engine(ledger_engine: Engine) -> Engine:
    seed_reference_rows(ledger_engine, job_count=3)
    return ledger_engine


def application_record(
    number: int = 1,
    *,
    state: ApplicationState = ApplicationState.DISCOVERED,
) -> ApplicationRecord:
    return ApplicationRecord(
        application_id=f"application-{number}",
        job_id=f"job-{number}",
        release_id="release-1",
        current_state=state,
        resume_sha256=SHA_A,
        policy_sha256=SHA_B,
        idempotency_key=f"{number + 100:064x}",
        created_at=NOW,
        updated_at=NOW,
        last_transition_at=NOW,
    )


@pytest.fixture
def application_factory() -> Callable[..., ApplicationRecord]:
    return application_record
