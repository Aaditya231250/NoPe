from __future__ import annotations

import pytest
from pydantic import ValidationError

from nope.runtime.submission_recovery import (
    RecoveryAction,
    SubmissionRecoveryObservation,
    recover_submission,
)

pytestmark = pytest.mark.offline


def observation(**updates: object) -> SubmissionRecoveryObservation:
    values: dict[str, object] = {
        "application_id": "application-1",
        "attempt_id": "attempt-1",
        "intent_persisted": True,
        "click_started": None,
        "explicit_pre_side_effect_failure": False,
        "receipt_matches_attempt": False,
    }
    values.update(updates)
    return SubmissionRecoveryObservation.model_validate(values)


def test_crash_before_durable_intent_can_resume() -> None:
    decision = recover_submission(
        observation(
            attempt_id=None,
            intent_persisted=False,
            click_started=False,
        )
    )

    assert decision.action is RecoveryAction.NO_DURABLE_ATTEMPT
    assert decision.scheduler_may_resume
    assert not decision.terminal


def test_matching_receipt_recovers_as_confirmed() -> None:
    decision = recover_submission(
        observation(
            click_started=True,
            receipt_matches_attempt=True,
            confirmation_evidence_ids=("evidence-1",),
        )
    )

    assert decision.action is RecoveryAction.CONFIRMED
    assert decision.terminal
    assert not decision.scheduler_may_resume


def test_explicit_pre_side_effect_failure_is_terminal_in_single_pass_v1() -> None:
    decision = recover_submission(
        observation(
            click_started=False,
            explicit_pre_side_effect_failure=True,
        )
    )

    assert decision.action is RecoveryAction.FAILED_BEFORE_SIDE_EFFECT
    assert decision.terminal
    assert not decision.scheduler_may_resume


@pytest.mark.parametrize("click_started", [None, False, True])
def test_any_unproven_persisted_attempt_becomes_uncertain(
    click_started: bool | None,
) -> None:
    decision = recover_submission(observation(click_started=click_started))

    assert decision.action is RecoveryAction.UNCERTAIN
    assert decision.terminal
    assert not decision.scheduler_may_resume


def test_receipt_without_evidence_is_rejected() -> None:
    with pytest.raises(ValidationError, match="requires confirmation evidence"):
        observation(receipt_matches_attempt=True)
