from __future__ import annotations

from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, event

DEFAULT_DATABASE_URL = "sqlite:///nope.db"


class DatabaseConfigurationError(ValueError):
    """Raised when a database URL is outside the supported local SQLite boundary."""


def _database_path(url: sa.engine.URL) -> Path | None:
    if url.database in {None, "", ":memory:"}:
        return None
    return Path(str(url.database)).resolve()


def _secure_database_files(path: Path | None) -> None:
    if path is None:
        return
    for candidate in (path, Path(f"{path}-wal"), Path(f"{path}-shm")):
        if candidate.exists():
            candidate.chmod(0o600)


def create_sqlite_engine(database_url: str = DEFAULT_DATABASE_URL) -> Engine:
    """Create the one-process SQLite engine used by the operational ledger."""

    url = sa.engine.make_url(database_url)
    if url.drivername not in {"sqlite", "sqlite+pysqlite"}:
        raise DatabaseConfigurationError("NoPe V1 supports SQLite databases only")

    database_path = _database_path(url)
    engine = sa.create_engine(
        url,
        connect_args={"check_same_thread": False, "timeout": 30.0},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def configure_sqlite(dbapi_connection: object, _connection_record: object) -> None:
        cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=30000")
            if url.database not in {None, "", ":memory:"}:
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA synchronous=FULL")
        finally:
            cursor.close()
        _secure_database_files(database_path)

    @event.listens_for(engine, "checkin")
    def secure_sqlite_files(_dbapi_connection: object, _connection_record: object) -> None:
        _secure_database_files(database_path)

    return engine


def migrate_database(
    database_url: str,
    *,
    revision: str = "head",
    alembic_ini: Path | str = "alembic.ini",
) -> None:
    """Run the checked-in Alembic history against a local SQLite database."""

    # Validate before Alembic gets an opportunity to construct an engine.
    create_sqlite_engine(database_url).dispose()
    config = Config(str(alembic_ini))
    config.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(config, revision)
    _secure_database_files(_database_path(sa.engine.make_url(database_url)))
