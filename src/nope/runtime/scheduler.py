from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from nope.contracts.enums import SchedulerAction
from nope.contracts.runtime import CampaignHealth, SchedulerDecision


class RampMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    duplicate_submissions: int = Field(ge=0)
    incorrect_sensitive_answers: int = Field(ge=0)
    uncertain_submissions: int = Field(ge=0)
    required_field_mapping_accuracy: float = Field(ge=0.0, le=1.0)
    browser_failure_rate: float = Field(ge=0.0, le=1.0)


def evaluate_campaign_health(
    health: CampaignHealth,
    *,
    active_browser_workers: int,
    active_submission_workers: int,
) -> SchedulerDecision:
    stop_reasons: list[str] = []
    if health.duplicate_risk_detected:
        stop_reasons.append("DUPLICATE_RISK_DETECTED")
    if health.incorrect_sensitive_answer_detected:
        stop_reasons.append("INCORRECT_SENSITIVE_ANSWER_DETECTED")
    if health.submission_uncertain_count >= 1:
        stop_reasons.append("SUBMISSION_UNCERTAIN")
    if health.release_hash_drift_detected:
        stop_reasons.append("RELEASE_HASH_DRIFT")
    if health.paid_budget_hard_stop_reached:
        stop_reasons.append("PAID_BUDGET_HARD_STOP")
    if stop_reasons:
        return SchedulerDecision(
            action=SchedulerAction.STOP_CAMPAIGN,
            active_browser_workers=max(1, active_browser_workers),
            active_submission_workers=max(1, active_submission_workers),
            reason_codes=tuple(stop_reasons),
        )

    reduce_reasons: list[str] = []
    if health.sample_size > 0 and health.browser_failure_rate >= 0.20:
        reduce_reasons.append("BROWSER_FAILURE_RATE")
    if health.sample_size > 0 and health.changed_form_rate >= 0.10:
        reduce_reasons.append("CHANGED_FORM_RATE")
    if reduce_reasons:
        return SchedulerDecision(
            action=SchedulerAction.REDUCE_WORKERS,
            active_browser_workers=max(1, active_browser_workers - 1),
            active_submission_workers=max(1, active_submission_workers - 1),
            reason_codes=tuple(reduce_reasons),
        )

    return SchedulerDecision(
        action=SchedulerAction.CONTINUE,
        active_browser_workers=max(1, active_browser_workers),
        active_submission_workers=max(1, active_submission_workers),
        reason_codes=(),
    )


def can_promote_concurrency(metrics: RampMetrics) -> bool:
    return (
        metrics.duplicate_submissions == 0
        and metrics.incorrect_sensitive_answers == 0
        and metrics.uncertain_submissions == 0
        and metrics.required_field_mapping_accuracy > 0.99
        and metrics.browser_failure_rate < 0.10
    )

