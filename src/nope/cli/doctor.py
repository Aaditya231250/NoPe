from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from nope.config.settings import NoPeSettings
from nope.persistence.engine import DEFAULT_DATABASE_URL, create_sqlite_engine
from nope.persistence.repositories import SqliteLedger

SCHEMA_HEAD = "0001_gate1_schema"


def inspect_database(database_url: str | None = None) -> dict[str, Any]:
    """Inspect, but never create or migrate, the configured operational ledger."""

    resolved_url: str = database_url or os.getenv("NOPE_DATABASE_URL") or DEFAULT_DATABASE_URL
    url = sa.engine.make_url(resolved_url)
    diagnostic: dict[str, Any] = {
        "url_driver": url.drivername,
        "exists": False,
        "schema_revision": None,
        "schema_current": False,
        "integrity_check": None,
        "table_count": 0,
        "latest_release_id": None,
        "latest_release_state": None,
    }
    if url.drivername not in {"sqlite", "sqlite+pysqlite"}:
        diagnostic["error"] = "NoPe V1 supports SQLite databases only"
        return diagnostic
    if (
        isinstance(url.database, str)
        and url.database not in {"", ":memory:"}
        and not Path(url.database).exists()
    ):
        return diagnostic

    engine = create_sqlite_engine(resolved_url)
    try:
        with engine.connect() as connection:
            table_names = set(sa.inspect(connection).get_table_names())
            diagnostic["exists"] = True
            diagnostic["table_count"] = len(table_names)
            diagnostic["integrity_check"] = connection.exec_driver_sql(
                "PRAGMA quick_check"
            ).scalar_one()
            if "alembic_version" in table_names:
                revision = connection.exec_driver_sql(
                    "SELECT version_num FROM alembic_version"
                ).scalar_one_or_none()
                diagnostic["schema_revision"] = revision
                diagnostic["schema_current"] = revision == SCHEMA_HEAD
            if "run_releases" in table_names:
                latest = SqliteLedger(connection).latest_release()
                if latest is not None:
                    diagnostic["latest_release_id"] = latest.release_id
                    diagnostic["latest_release_state"] = latest.state.value
    except sa.exc.SQLAlchemyError as error:
        diagnostic["error"] = str(error)
    finally:
        engine.dispose()
    return diagnostic


def doctor_payload(
    settings: NoPeSettings,
    *,
    database_url: str | None = None,
) -> dict[str, Any]:
    database = inspect_database(database_url)
    capability_error: str | None = None
    capabilities: dict[str, Any] | None = None
    try:
        # Doctor does not infer attendance or authorize a side effect. Non-offline
        # readiness is therefore evaluated by the campaign composition root later.
        resolved = settings.capabilities(
            run_id="doctor",
            release=None,
            attended=False,
        )
        capabilities = resolved.model_dump(mode="json")
    except ValueError as error:
        capability_error = str(error)

    safety = settings.safety().model_dump(mode="json")
    return {
        **safety,
        "configuration_sha256": settings.sha256(),
        "capabilities": capabilities,
        "capability_error": capability_error,
        "database": database,
        "readiness": {
            "safe_defaults": safety
            == {
                "app_mode": "offline_fixture",
                "model_provider": "mock",
                "web_provider": "fixture",
                "submission_enabled": False,
                "external_network_enabled": False,
            },
            "capabilities_resolved": capabilities is not None,
            "database_schema_current": bool(database["schema_current"]),
            "candidate_contact_complete": bool(
                settings.candidate.email.strip() and settings.candidate.phone.strip()
            ),
        },
    }
