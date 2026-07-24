"""SQLite persistence contracts."""

from nope.persistence.browser_sink import SqliteBrowserFailureSink
from nope.persistence.engine import create_sqlite_engine, migrate_database
from nope.persistence.repositories import (
    ConcurrencyConflictError,
    LedgerIntegrityError,
    RecordNotFoundError,
    SqliteLedger,
)
from nope.persistence.uow import UnitOfWork
from nope.persistence.writing_sink import SqliteWritingAuditSink

__all__ = [
    "ConcurrencyConflictError",
    "LedgerIntegrityError",
    "RecordNotFoundError",
    "SqliteBrowserFailureSink",
    "SqliteLedger",
    "SqliteWritingAuditSink",
    "UnitOfWork",
    "create_sqlite_engine",
    "migrate_database",
]
