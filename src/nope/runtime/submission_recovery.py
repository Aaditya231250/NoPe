from __future__ import annotations

from enum import StrEnum

from pydantic import model_validator

from nope.contracts.base import ContractModel


class RecoveryAction(StrEnum):
    NO_DURABLE_ATTEMPT = "no_durable_attempt"
    CONFIRMED = "confirmed"
    FAILED_BEFORE_SIDE_EFFECT = "failed_before_side_effect"
    UNCERTAIN = "uncertain"


class SubmissionRecoveryObservation(ContractModel):
    application_id: str
    attempt_id: str | None
    intent_persisted: bool
    click_started: bool | None
    explicit_pre_side_effect_failure: bool
    receipt_matches_attempt: bool
    confirmation_evidence_ids: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_observation(self) -> SubmissionRecoveryObservation:
        if self.intent_persisted and self.attempt_id is None:
            raise ValueError("persisted submission intent requires an attempt ID")
        if not self.intent_persisted and self.attempt_id is not None:
            raise ValueError("attempt ID cannot exist without persisted intent")
        if self.explicit_pre_side_effect_failure and self.click_started is not False:
            raise ValueError("pre-side-effect failure requires explicit click_started=false")
        if self.receipt_matches_attempt and not self.confirmation_evidence_ids:
            raise ValueError("matching receipt requires confirmation evidence")
        return self


class SubmissionRecoveryDecision(ContractModel):
    application_id: str
    attempt_id: str | None
    action: RecoveryAction
    terminal: bool
    scheduler_may_resume: bool
    reason_code: str


def recover_submission(
    observation: SubmissionRecoveryObservation,
) -> SubmissionRecoveryDecision:
    """Classify a crash without ever retrying a possibly completed side effect."""

    if not observation.intent_persisted:
        return SubmissionRecoveryDecision(
            application_id=observation.application_id,
            attempt_id=None,
            action=RecoveryAction.NO_DURABLE_ATTEMPT,
            terminal=False,
            scheduler_may_resume=True,
            reason_code="NO_DURABLE_SUBMISSION_INTENT",
        )
    if observation.receipt_matches_attempt:
        return SubmissionRecoveryDecision(
            application_id=observation.application_id,
            attempt_id=observation.attempt_id,
            action=RecoveryAction.CONFIRMED,
            terminal=True,
            scheduler_may_resume=False,
            reason_code="MATCHING_SUBMISSION_RECEIPT_FOUND",
        )
    if observation.explicit_pre_side_effect_failure:
        return SubmissionRecoveryDecision(
            application_id=observation.application_id,
            attempt_id=observation.attempt_id,
            action=RecoveryAction.FAILED_BEFORE_SIDE_EFFECT,
            terminal=True,
            scheduler_may_resume=False,
            reason_code="EXPLICIT_PRE_SIDE_EFFECT_FAILURE",
        )
    return SubmissionRecoveryDecision(
        application_id=observation.application_id,
        attempt_id=observation.attempt_id,
        action=RecoveryAction.UNCERTAIN,
        terminal=True,
        scheduler_may_resume=False,
        reason_code="SUBMISSION_SIDE_EFFECT_UNPROVEN",
    )
