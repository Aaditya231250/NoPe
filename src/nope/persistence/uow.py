from __future__ import annotations

from types import TracebackType

from sqlalchemy import Connection, Engine

from nope.persistence.repositories import SqliteLedger


class UnitOfWork:
    """Short SQL transaction with an explicitly scoped repository facade."""

    def __init__(self, engine: Engine, *, run_id: str | None = None) -> None:
        self._engine = engine
        self._run_id = run_id
        self._connection: Connection | None = None
        self._transaction: object | None = None
        self.ledger: SqliteLedger | None = None

    def __enter__(self) -> SqliteLedger:
        if self._connection is not None:
            raise RuntimeError("a UnitOfWork cannot be entered twice")
        self._connection = self._engine.connect()
        self._transaction = self._connection.begin()
        self.ledger = SqliteLedger(self._connection, default_run_id=self._run_id)
        return self.ledger

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if self._connection is None or self._transaction is None:
            return
        try:
            if exc_type is None:
                self._transaction.commit()  # type: ignore[attr-defined]
            else:
                self._transaction.rollback()  # type: ignore[attr-defined]
        finally:
            self._connection.close()
            self._connection = None
            self._transaction = None
            self.ledger = None

