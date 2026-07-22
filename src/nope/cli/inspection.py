from __future__ import annotations

from pathlib import Path
from typing import Annotated

import sqlalchemy as sa
import typer

from nope.cli._output import emit_json, fail
from nope.cli.doctor import inspect_database
from nope.persistence.engine import DEFAULT_DATABASE_URL, create_sqlite_engine
from nope.persistence.repositories import LedgerError, SqliteLedger

ledger_app = typer.Typer(no_args_is_help=True, help="Read-only operational-ledger inspection.")
release_app = typer.Typer(no_args_is_help=True, help="Read-only release inspection.")


@ledger_app.command("inspect")
def inspect_ledger(
    database_url: Annotated[str, typer.Option("--database-url")] = DEFAULT_DATABASE_URL,
) -> None:
    """Show aggregate ledger health without creating, migrating, or mutating a database."""

    _require_existing_database(database_url)
    diagnostic = inspect_database(database_url)
    if not diagnostic.get("schema_current") or diagnostic.get("integrity_check") != "ok":
        fail("ledger is not at the current healthy schema")
    engine = create_sqlite_engine(database_url)
    try:
        with engine.connect() as connection:
            ledger = SqliteLedger(connection)
            recoveries = ledger.pending_submission_recovery()
            payload = {
                "database": {
                    "integrity_check": diagnostic["integrity_check"],
                    "schema_revision": diagnostic["schema_revision"],
                },
                "model_cost_microusd": ledger.total_model_cost_microusd(),
                "pending_submission_recovery": [
                    {
                        "application_id": recovery.application_id,
                        "attempt_id": recovery.attempt_id,
                        "classification": recovery.classification,
                        "side_effect_may_have_occurred": (recovery.side_effect_may_have_occurred),
                    }
                    for recovery in recoveries
                ],
                "state_counts": ledger.state_counts(),
                "submission_receipt_count": ledger.submission_receipt_count(),
            }
    except (sa.exc.SQLAlchemyError, LedgerError):
        fail("ledger inspection failed")
    finally:
        engine.dispose()
    emit_json(payload)


@release_app.command("status")
def release_status(
    database_url: Annotated[str, typer.Option("--database-url")] = DEFAULT_DATABASE_URL,
) -> None:
    """Show the latest frozen release metadata and gate summaries without artifact paths."""

    _require_existing_database(database_url)
    diagnostic = inspect_database(database_url)
    if not diagnostic.get("schema_current") or diagnostic.get("integrity_check") != "ok":
        fail("ledger is not at the current healthy schema")
    engine = create_sqlite_engine(database_url)
    try:
        with engine.connect() as connection:
            ledger = SqliteLedger(connection)
            release = ledger.latest_release()
            gate_history = (
                [] if release is None else ledger.release_gate_history(release.release_id)
            )
            payload = {
                "database": {
                    "integrity_check": diagnostic["integrity_check"],
                    "schema_revision": diagnostic["schema_revision"],
                },
                "gate_history": [_gate_summary(item) for item in gate_history],
                "release": (
                    None
                    if release is None
                    else {
                        "hashes": release.hashes.model_dump(mode="json"),
                        "release_id": release.release_id,
                        "release_sha256": release.release_sha256,
                        "state": release.state.value,
                        "version": release.version,
                    }
                ),
            }
    except (sa.exc.SQLAlchemyError, LedgerError):
        fail("release inspection failed")
    finally:
        engine.dispose()
    emit_json(payload)


def _require_existing_database(database_url: str) -> None:
    try:
        url = sa.engine.make_url(database_url)
    except sa.exc.ArgumentError:
        fail("database URL is invalid")
    if url.drivername not in {"sqlite", "sqlite+pysqlite"}:
        fail("NoPe V1 inspection supports SQLite files only")
    if not isinstance(url.database, str) or url.database in {"", ":memory:"}:
        fail("inspection requires an existing SQLite file")
    path = Path(url.database).expanduser()
    if not path.is_file():
        fail("database does not exist")


def _gate_summary(row: dict[str, object]) -> dict[str, object]:
    return {
        "gate": row["gate"],
        "measurement_id": row["measurement_id"],
        "passed": bool(row["passed"]),
        "reason_codes": row["reason_codes"],
        "recorded_at": str(row["recorded_at"]),
    }
