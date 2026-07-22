from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from nope.contracts.enums import FitTier
from nope.cost.ledger import (
    AtomicCostLedger,
    CostEntry,
    CostLedger,
    CostLedgerError,
    CostReservation,
    ReservationNotFoundError,
    append_entry,
    budget_snapshot,
)
from nope.policy.models import PaidBudgetPolicy, TierBudgetPolicy
from nope.policy.reasons import BudgetReasonCode

pytestmark = pytest.mark.offline


def policy(
    *,
    hard_stop: str = "5",
    stage_limit: str = "5",
    per_application: str = "5",
) -> PaidBudgetPolicy:
    return PaidBudgetPolicy(
        total_budget_usd=Decimal(hard_stop),
        warning_usd=Decimal("2"),
        disable_deep_research_usd=Decimal("4"),
        hard_stop_usd=Decimal(hard_stop),
        stage_budgets_usd={"writing": Decimal(stage_limit)},
        tier_budgets={
            tier: TierBudgetPolicy(
                max_ai_cost_per_application_usd=Decimal(per_application),
                deep_company_research=tier is FitTier.A,
                max_answer_rewrites=0,
            )
            for tier in (FitTier.A, FitTier.B, FitTier.C)
        },
    )


def reservation(identifier: str, *, amount: str = "1") -> CostReservation:
    return CostReservation(
        reservation_id=identifier,
        application_id=f"app-{identifier}",
        stage="writing",
        tier=FitTier.B,
        projected_cost_usd=Decimal(amount),
    )


def entry(identifier: str, *, amount: str = "1") -> CostEntry:
    return CostEntry(
        entry_id=f"entry-{identifier}",
        call_id=f"call-{identifier}",
        application_id=f"app-{identifier}",
        stage="writing",
        tier=FitTier.B,
        amount_usd=Decimal(amount),
        recorded_at=datetime(2026, 7, 22, tzinfo=UTC),
    )


def test_pure_ledger_append_and_projected_snapshot() -> None:
    empty = CostLedger()
    updated = append_entry(empty, entry("one", amount="0.75"))
    snapshot = budget_snapshot(updated, (reservation("two", amount="1.25"),))

    assert empty.entries == ()
    assert len(updated.entries) == 1
    assert snapshot.total_spent_usd == Decimal("2.00")
    assert snapshot.stage_spent_usd == {"writing": Decimal("2.00")}


def test_atomic_reservations_stop_at_global_hard_limit() -> None:
    ledger = AtomicCostLedger(policy())

    decisions = [ledger.reserve(reservation(str(index))) for index in range(6)]

    assert [decision.allowed for decision in decisions] == [True] * 5 + [False]
    assert decisions[-1].reason_code is BudgetReasonCode.GLOBAL_HARD_STOP
    assert ledger.projected_snapshot().total_spent_usd == Decimal("5")


def test_concurrent_reservations_cannot_overspend() -> None:
    ledger = AtomicCostLedger(policy())

    with ThreadPoolExecutor(max_workers=12) as executor:
        decisions = list(
            executor.map(
                ledger.reserve,
                (reservation(str(index)) for index in range(20)),
            )
        )

    assert sum(decision.allowed for decision in decisions) == 5
    assert ledger.projected_snapshot().total_spent_usd == Decimal("5")


def test_commit_releases_projection_and_records_actual_cost() -> None:
    ledger = AtomicCostLedger(policy())
    pending = reservation("one", amount="2")
    assert ledger.reserve(pending).allowed

    ledger.commit("one", entry("one", amount="1.5"))

    assert ledger.projected_snapshot().total_spent_usd == Decimal("1.5")
    assert ledger.contract_snapshot().hard_stop_usd == Decimal("5")
    with pytest.raises(ReservationNotFoundError):
        ledger.release("one")


def test_commit_rejects_cost_above_admitted_projection() -> None:
    ledger = AtomicCostLedger(policy())
    assert ledger.reserve(reservation("one", amount="1")).allowed

    with pytest.raises(CostLedgerError, match="exceeds"):
        ledger.commit("one", entry("one", amount="1.01"))
    assert ledger.projected_snapshot().total_spent_usd == Decimal("1")


def test_stage_and_tier_limits_are_projected_before_paid_call() -> None:
    stage_ledger = AtomicCostLedger(policy(stage_limit="1"))
    tier_ledger = AtomicCostLedger(policy(per_application="0.5"))

    assert stage_ledger.reserve(reservation("one", amount="1")).allowed
    stage_denied = stage_ledger.reserve(reservation("two", amount="0.01"))
    tier_denied = tier_ledger.reserve(reservation("one", amount="0.51"))

    assert stage_denied.reason_code is BudgetReasonCode.STAGE_BUDGET_EXCEEDED
    assert tier_denied.reason_code is BudgetReasonCode.TIER_APPLICATION_BUDGET_EXCEEDED

