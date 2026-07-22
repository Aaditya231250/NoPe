from __future__ import annotations

from datetime import datetime

from nope.contracts.enums import ATSKind, ReleaseGateKind
from nope.contracts.releases import ReleaseGateDecision, ReleaseGateMeasurement, ReleaseGateRatio

SHADOW_RATIO_METRICS = frozenset(
    {
        "required_field_mapping_accuracy",
        "sensitive_field_mapping_accuracy",
        "answer_factual_correction_rate",
        "changed_form_rate",
        "browser_completion_rate",
    }
)
SHADOW_SCALAR_METRICS = frozenset(
    {
        "mean_preparation_seconds",
        "p95_preparation_seconds",
        "mean_browser_seconds",
        "p95_browser_seconds",
    }
)
PILOT_SCENARIOS = frozenset(
    {"standard_form", "custom_free_text", "sponsorship_location_demographic"}
)


def _ratios_by_id(measurement: ReleaseGateMeasurement) -> dict[str, ReleaseGateRatio]:
    return {metric.metric_id: metric for metric in measurement.ratios}


def evaluate_release_gate(
    measurement: ReleaseGateMeasurement,
    *,
    evaluated_at: datetime,
    evaluator_version: str,
) -> ReleaseGateDecision:
    reasons: list[str] = []
    ratios = _ratios_by_id(measurement)

    if measurement.gate is ReleaseGateKind.SHADOW:
        if len(measurement.sample_ids) < 20:
            reasons.append("SHADOW_SAMPLE_TOO_SMALL")
        required_ats_counts = {ATSKind.ASHBY: 7, ATSKind.GREENHOUSE: 7, ATSKind.LEVER: 6}
        for ats_kind, minimum in required_ats_counts.items():
            if measurement.ats_sample_counts.get(ats_kind, 0) < minimum:
                reasons.append(f"SHADOW_{ats_kind.value.upper()}_SAMPLE_TOO_SMALL")
        missing_ratios = SHADOW_RATIO_METRICS.difference(ratios)
        if missing_ratios:
            reasons.append("SHADOW_RATIO_METRICS_MISSING")
        missing_scalars = SHADOW_SCALAR_METRICS.difference(measurement.scalar_metrics)
        if missing_scalars:
            reasons.append("SHADOW_TIMING_METRICS_MISSING")
    elif measurement.gate is ReleaseGateKind.PILOT:
        if len(measurement.sample_ids) != 3:
            reasons.append("PILOT_REQUIRES_EXACTLY_THREE_SAMPLES")
        if set(measurement.scenario_labels) != PILOT_SCENARIOS:
            reasons.append("PILOT_SCENARIOS_INCOMPLETE")
        zero_error_metrics = (
            "unsupported_factual_claims",
            "incorrect_sensitive_answers",
            "duplicate_submissions",
            "unexpected_submit_actions",
            "submission_uncertain_count",
        )
        for metric_id in zero_error_metrics:
            metric = ratios.get(metric_id)
            if metric is None:
                reasons.append(f"PILOT_{metric_id.upper()}_MISSING")
            elif metric.numerator != 0:
                reasons.append(f"PILOT_{metric_id.upper()}_NONZERO")
        mapping = ratios.get("required_field_mapping_accuracy")
        if mapping is None:
            reasons.append("PILOT_REQUIRED_FIELD_MAPPING_ACCURACY_MISSING")
        elif mapping.numerator != mapping.denominator:
            reasons.append("PILOT_REQUIRED_FIELD_MAPPING_NOT_PERFECT")
        receipts = ratios.get("confirmed_submission_receipts")
        if receipts is None:
            reasons.append("PILOT_CONFIRMED_RECEIPTS_MISSING")
        elif receipts.numerator != 3 or receipts.denominator != 3:
            reasons.append("PILOT_CONFIRMED_RECEIPTS_NOT_THREE_OF_THREE")
    else:
        reasons.append("RAMP_GATE_REQUIRES_CAMPAIGN_SCHEDULER")

    return ReleaseGateDecision(
        release_id=measurement.release_id,
        measurement_id=measurement.measurement_id,
        gate=measurement.gate,
        passed=not reasons,
        reason_codes=tuple(reasons),
        evaluator_version=evaluator_version,
        evaluated_at=evaluated_at,
    )
