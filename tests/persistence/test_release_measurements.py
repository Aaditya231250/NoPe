from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import Engine

from nope.contracts.enums import ATSKind, ReleaseGateKind, ReleaseState
from nope.contracts.releases import (
    ReleaseGateDecision,
    ReleaseGateMeasurement,
    ReleaseGateRatio,
)
from nope.persistence.repositories import ConcurrencyConflictError, LedgerIntegrityError
from nope.persistence.uow import UnitOfWork

pytestmark = pytest.mark.offline

NOW = datetime(2026, 7, 22, 9, 30, tzinfo=UTC)


def _measurement() -> ReleaseGateMeasurement:
    return ReleaseGateMeasurement(
        measurement_id="shadow-1",
        release_id="release-1",
        gate=ReleaseGateKind.SHADOW,
        sample_ids=tuple(f"sample-{index}" for index in range(20)),
        ats_sample_counts={ATSKind.ASHBY: 7, ATSKind.GREENHOUSE: 7, ATSKind.LEVER: 6},
        ratios=(
            ReleaseGateRatio(
                metric_id="required_field_mapping_accuracy",
                numerator=99,
                denominator=100,
            ),
        ),
        scalar_metrics={"p95_browser_seconds": Decimal("24.5")},
        evaluator_version="gate-v1",
        artifact_paths=("artifacts/shadow.json",),
        recorded_at=NOW,
    )


def _decision(*, measurement_id: str = "shadow-1") -> ReleaseGateDecision:
    return ReleaseGateDecision(
        release_id="release-1",
        measurement_id=measurement_id,
        gate=ReleaseGateKind.SHADOW,
        passed=True,
        reason_codes=(),
        evaluator_version="gate-v1",
        evaluated_at=NOW,
    )


def test_release_measurement_and_decision_round_trip(
    seeded_ledger_engine: Engine,
) -> None:
    with UnitOfWork(seeded_ledger_engine) as ledger:
        ledger.record_release_gate(_measurement(), _decision())

    with UnitOfWork(seeded_ledger_engine) as ledger:
        history = ledger.release_gate_history("release-1")

    assert len(history) == 1
    assert history[0]["passed"] is True
    assert history[0]["sample_ids"] == [f"sample-{index}" for index in range(20)]
    assert history[0]["scalar_metrics"] == {"p95_browser_seconds": "24.5"}


def test_mismatched_release_measurement_is_rejected(
    seeded_ledger_engine: Engine,
) -> None:
    with pytest.raises(LedgerIntegrityError, match="do not match"):
        with UnitOfWork(seeded_ledger_engine) as ledger:
            ledger.record_release_gate(_measurement(), _decision(measurement_id="other"))


def test_release_state_transition_uses_compare_and_swap(
    seeded_ledger_engine: Engine,
) -> None:
    with UnitOfWork(seeded_ledger_engine) as ledger:
        ledger.transition_release(
            "release-1",
            from_state=ReleaseState.POLICY_FROZEN,
            to_state=ReleaseState.PILOT_IN_PROGRESS,
            occurred_at=NOW,
        )
        assert ledger.get_release("release-1").state is ReleaseState.PILOT_IN_PROGRESS

    with pytest.raises(ConcurrencyConflictError, match="state changed"):
        with UnitOfWork(seeded_ledger_engine) as ledger:
            ledger.transition_release(
                "release-1",
                from_state=ReleaseState.POLICY_FROZEN,
                to_state=ReleaseState.PILOT_IN_PROGRESS,
                occurred_at=NOW,
            )
