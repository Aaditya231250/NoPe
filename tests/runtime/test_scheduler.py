from __future__ import annotations

import pytest

from nope.contracts.enums import SchedulerAction
from nope.contracts.runtime import CampaignHealth
from nope.runtime.scheduler import RampMetrics, can_promote_concurrency, evaluate_campaign_health

pytestmark = pytest.mark.offline


def healthy_campaign(**overrides: object) -> CampaignHealth:
    values: dict[str, object] = {
        "sample_size": 20,
        "browser_failure_rate": 0.0,
        "changed_form_rate": 0.0,
        "submission_uncertain_count": 0,
        "duplicate_risk_detected": False,
        "incorrect_sensitive_answer_detected": False,
        "release_hash_drift_detected": False,
        "paid_budget_hard_stop_reached": False,
    }
    values.update(overrides)
    return CampaignHealth.model_validate(values)


def test_first_uncertain_submission_stops_campaign() -> None:
    decision = evaluate_campaign_health(
        healthy_campaign(submission_uncertain_count=1),
        active_browser_workers=4,
        active_submission_workers=4,
    )

    assert decision.action is SchedulerAction.STOP_CAMPAIGN
    assert "SUBMISSION_UNCERTAIN" in decision.reason_codes


def test_failure_rate_reduces_workers_but_never_below_one() -> None:
    decision = evaluate_campaign_health(
        healthy_campaign(browser_failure_rate=0.2),
        active_browser_workers=1,
        active_submission_workers=1,
    )

    assert decision.action is SchedulerAction.REDUCE_WORKERS
    assert decision.active_browser_workers == 1
    assert decision.active_submission_workers == 1


def test_promotion_requires_strict_quality_thresholds() -> None:
    safe = RampMetrics(
        duplicate_submissions=0,
        incorrect_sensitive_answers=0,
        uncertain_submissions=0,
        required_field_mapping_accuracy=0.995,
        browser_failure_rate=0.05,
    )
    boundary = safe.model_copy(update={"required_field_mapping_accuracy": 0.99})

    assert can_promote_concurrency(safe)
    assert not can_promote_concurrency(boundary)

