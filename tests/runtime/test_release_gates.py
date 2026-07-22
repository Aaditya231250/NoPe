from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from nope.contracts.enums import ATSKind, ReleaseGateKind
from nope.contracts.releases import ReleaseGateMeasurement, ReleaseGateRatio
from nope.runtime.release_gates import evaluate_release_gate

pytestmark = pytest.mark.offline

NOW = datetime(2026, 7, 22, tzinfo=UTC)


def ratio(metric_id: str, numerator: int, denominator: int = 3) -> ReleaseGateRatio:
    return ReleaseGateRatio(
        metric_id=metric_id,
        numerator=numerator,
        denominator=denominator,
    )


def test_complete_shadow_measurement_passes_structure_gate() -> None:
    measurement = ReleaseGateMeasurement(
        measurement_id="shadow-1",
        release_id="release-1",
        gate=ReleaseGateKind.SHADOW,
        sample_ids=tuple(f"sample-{number}" for number in range(20)),
        ats_sample_counts={ATSKind.ASHBY: 7, ATSKind.GREENHOUSE: 7, ATSKind.LEVER: 6},
        ratios=(
            ratio("required_field_mapping_accuracy", 99, 100),
            ratio("sensitive_field_mapping_accuracy", 20, 20),
            ratio("answer_factual_correction_rate", 1, 20),
            ratio("changed_form_rate", 1, 20),
            ratio("browser_completion_rate", 19, 20),
        ),
        scalar_metrics={
            "mean_preparation_seconds": Decimal("4.2"),
            "p95_preparation_seconds": Decimal("8.1"),
            "mean_browser_seconds": Decimal("15.0"),
            "p95_browser_seconds": Decimal("24.0"),
        },
        evaluator_version="gate1",
        artifact_paths=("artifacts/shadow/report.json",),
        recorded_at=NOW,
    )

    decision = evaluate_release_gate(
        measurement,
        evaluated_at=NOW,
        evaluator_version="gate1",
    )
    assert decision.passed


def pilot_measurement(*, uncertain: int = 0) -> ReleaseGateMeasurement:
    return ReleaseGateMeasurement(
        measurement_id="pilot-1",
        release_id="release-1",
        gate=ReleaseGateKind.PILOT,
        sample_ids=("pilot-standard", "pilot-custom", "pilot-sensitive"),
        ats_sample_counts={ATSKind.ASHBY: 1, ATSKind.GREENHOUSE: 1, ATSKind.LEVER: 1},
        scenario_labels=(
            "standard_form",
            "custom_free_text",
            "sponsorship_location_demographic",
        ),
        ratios=(
            ratio("unsupported_factual_claims", 0),
            ratio("incorrect_sensitive_answers", 0),
            ratio("duplicate_submissions", 0),
            ratio("unexpected_submit_actions", 0),
            ratio("submission_uncertain_count", uncertain),
            ratio("required_field_mapping_accuracy", 12, 12),
            ratio("confirmed_submission_receipts", 3, 3),
        ),
        evaluator_version="gate1",
        artifact_paths=("artifacts/pilot/report.json",),
        recorded_at=NOW,
    )


def test_zero_error_three_scenario_pilot_passes() -> None:
    decision = evaluate_release_gate(
        pilot_measurement(),
        evaluated_at=NOW,
        evaluator_version="gate1",
    )
    assert decision.passed


def test_one_uncertain_pilot_fails_release_gate() -> None:
    decision = evaluate_release_gate(
        pilot_measurement(uncertain=1),
        evaluated_at=NOW,
        evaluator_version="gate1",
    )
    assert not decision.passed
    assert "PILOT_SUBMISSION_UNCERTAIN_COUNT_NONZERO" in decision.reason_codes
