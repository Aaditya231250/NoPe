from __future__ import annotations

from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from nope.persistence.engine import create_sqlite_engine, migrate_database

pytestmark = pytest.mark.offline

EXPECTED_TABLES = {
    "alembic_version",
    "application_answers",
    "application_questions",
    "application_responses",
    "applications",
    "audit_events",
    "browser_runs",
    "candidate_facts",
    "companies",
    "eligibility_decisions",
    "fit_scores",
    "guardrail_evaluations",
    "job_snapshots",
    "jobs",
    "model_calls",
    "project_cards",
    "research_evidence",
    "release_gate_measurements",
    "run_releases",
    "runs",
    "submission_attempts",
    "submission_receipts",
}


def test_initial_migration_round_trip(tmp_path: Path) -> None:
    database_path = tmp_path / "nope-test.db"
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")

    command.upgrade(config, "head")
    engine = sa.create_engine(f"sqlite:///{database_path}")
    assert set(sa.inspect(engine).get_table_names()) == EXPECTED_TABLES

    command.downgrade(config, "base")
    assert sa.inspect(engine).get_table_names() == ["alembic_version"]
    engine.dispose()


def test_failure_diagnostics_tables_keep_response_and_reason_separate(tmp_path: Path) -> None:
    database_path = tmp_path / "diagnostics.db"
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
    command.upgrade(config, "head")

    inspector = sa.inspect(sa.create_engine(f"sqlite:///{database_path}"))
    response_columns = {column["name"] for column in inspector.get_columns("application_responses")}
    guardrail_columns = {
        column["name"] for column in inspector.get_columns("guardrail_evaluations")
    }

    assert {"response_id", "value", "source_kind", "model_call_id"} <= response_columns
    assert {
        "subject_id",
        "passed",
        "reason_code",
        "detail",
        "observed_value",
        "required_value",
        "policy_sha256",
    } <= guardrail_columns


def test_v1_schema_has_no_retry_or_remediation_backdoor(tmp_path: Path) -> None:
    database_path = tmp_path / "single-pass.db"
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
    command.upgrade(config, "head")

    table_names = set(
        sa.inspect(sa.create_engine(f"sqlite:///{database_path}")).get_table_names()
    )
    forbidden_fragments = ("remediation", "replay", "retry", "policy_patch")

    assert not any(
        fragment in table_name
        for table_name in table_names
        for fragment in forbidden_fragments
    )


def test_application_migration_and_wal_files_are_owner_only(tmp_path: Path) -> None:
    database_path = tmp_path / "private-ledger.db"
    database_url = f"sqlite:///{database_path}"
    migrate_database(database_url)
    engine = create_sqlite_engine(database_url)
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE permission_probe (value TEXT)")
        connection.exec_driver_sql("INSERT INTO permission_probe VALUES ('sensitive')")
    engine.dispose()

    assert database_path.stat().st_mode & 0o777 == 0o600
    for suffix in ("-wal", "-shm"):
        sidecar = Path(f"{database_path}{suffix}")
        if sidecar.exists():
            assert sidecar.stat().st_mode & 0o777 == 0o600
