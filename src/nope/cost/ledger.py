from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from threading import Lock

from pydantic import AwareDatetime, Field

from nope.contracts.base import ContractModel
from nope.contracts.enums import FitTier
from nope.contracts.runtime import CostLedgerSnapshot
from nope.policy.budgets import BudgetAdmission, BudgetRequest, BudgetSnapshot, admit_budget
from nope.policy.models import PaidBudgetPolicy


class CostLedgerError(ValueError):
    """Raised when a cost mutation violates an immutable ledger invariant."""


class ReservationNotFoundError(CostLedgerError):
    """Raised when a reservation has already been committed/released or never existed."""


class CostEntry(ContractModel):
    entry_id: str
    call_id: str
    application_id: str
    stage: str
    tier: FitTier
    amount_usd: Decimal = Field(ge=0)
    recorded_at: AwareDatetime


class CostReservation(ContractModel):
    reservation_id: str
    application_id: str
    stage: str
    tier: FitTier
    projected_cost_usd: Decimal = Field(gt=0)


class CostLedger(ContractModel):
    entries: tuple[CostEntry, ...] = ()


def append_entry(ledger: CostLedger, entry: CostEntry) -> CostLedger:
    """Pure append with idempotency and call uniqueness guards."""

    if any(existing.entry_id == entry.entry_id for existing in ledger.entries):
        raise CostLedgerError(f"duplicate cost entry_id: {entry.entry_id}")
    if any(existing.call_id == entry.call_id for existing in ledger.entries):
        raise CostLedgerError(f"duplicate model call cost: {entry.call_id}")
    return CostLedger(entries=(*ledger.entries, entry))


def budget_snapshot(
    ledger: CostLedger,
    reservations: tuple[CostReservation, ...] = (),
) -> BudgetSnapshot:
    """Pure projected snapshot including in-flight reservations."""

    total = Decimal("0")
    stage: dict[str, Decimal] = {}
    application: dict[str, Decimal] = {}
    for entry in ledger.entries:
        total += entry.amount_usd
        stage[entry.stage] = stage.get(entry.stage, Decimal("0")) + entry.amount_usd
        application[entry.application_id] = (
            application.get(entry.application_id, Decimal("0")) + entry.amount_usd
        )
    for reservation in reservations:
        total += reservation.projected_cost_usd
        stage[reservation.stage] = (
            stage.get(reservation.stage, Decimal("0")) + reservation.projected_cost_usd
        )
        application[reservation.application_id] = (
            application.get(reservation.application_id, Decimal("0"))
            + reservation.projected_cost_usd
        )
    return BudgetSnapshot(
        total_spent_usd=total,
        stage_spent_usd=stage,
        application_spent_usd=application,
    )


class AtomicCostLedger:
    """Serializes projection reservations so concurrent calls cannot overspend."""

    def __init__(self, policy: PaidBudgetPolicy, ledger: CostLedger | None = None) -> None:
        self._policy = policy
        self._ledger = ledger or CostLedger()
        self._reservations: dict[str, CostReservation] = {}
        self._lock = Lock()

    def reserve(self, reservation: CostReservation) -> BudgetAdmission:
        with self._lock:
            if reservation.reservation_id in self._reservations:
                raise CostLedgerError(
                    f"duplicate reservation_id: {reservation.reservation_id}"
                )
            snapshot = budget_snapshot(self._ledger, tuple(self._reservations.values()))
            admission = admit_budget(
                BudgetRequest(
                    application_id=reservation.application_id,
                    stage=reservation.stage,
                    tier=reservation.tier,
                    estimated_cost_usd=reservation.projected_cost_usd,
                ),
                snapshot,
                self._policy,
            )
            if admission.allowed:
                self._reservations[reservation.reservation_id] = reservation
            return admission

    def commit(self, reservation_id: str, entry: CostEntry) -> None:
        with self._lock:
            reservation = self._reservations.get(reservation_id)
            if reservation is None:
                raise ReservationNotFoundError(f"unknown reservation: {reservation_id}")
            if (
                entry.application_id != reservation.application_id
                or entry.stage != reservation.stage
                or entry.tier is not reservation.tier
            ):
                raise CostLedgerError("cost entry does not match its reservation dimensions")
            if entry.amount_usd > reservation.projected_cost_usd:
                raise CostLedgerError("actual cost exceeds the admitted projected cost")
            updated = append_entry(self._ledger, entry)
            self._ledger = updated
            del self._reservations[reservation_id]

    def release(self, reservation_id: str) -> None:
        with self._lock:
            if reservation_id not in self._reservations:
                raise ReservationNotFoundError(f"unknown reservation: {reservation_id}")
            del self._reservations[reservation_id]

    def ledger(self) -> CostLedger:
        with self._lock:
            return self._ledger

    def projected_snapshot(self) -> BudgetSnapshot:
        with self._lock:
            return budget_snapshot(self._ledger, tuple(self._reservations.values()))

    def contract_snapshot(self) -> CostLedgerSnapshot:
        projected = self.projected_snapshot()
        return CostLedgerSnapshot(
            total_spent_usd=projected.total_spent_usd,
            stage_spent_usd=projected.stage_spent_usd,
            hard_stop_usd=self._policy.hard_stop_usd,
        )


def make_cost_entry(
    *,
    entry_id: str,
    call_id: str,
    reservation: CostReservation,
    amount_usd: Decimal,
    recorded_at: datetime,
) -> CostEntry:
    """Convenience constructor that retains the reservation's dimensions."""

    return CostEntry(
        entry_id=entry_id,
        call_id=call_id,
        application_id=reservation.application_id,
        stage=reservation.stage,
        tier=reservation.tier,
        amount_usd=amount_usd,
        recorded_at=recorded_at,
    )
