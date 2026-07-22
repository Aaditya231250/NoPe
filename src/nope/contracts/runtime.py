from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import AwareDatetime, Field, model_validator

from nope.contracts.base import ContractModel, NonNegativeInt, PositiveInt, Score, Sha256
from nope.contracts.enums import (
    ApplicationState,
    ATSKind,
    GuardrailClass,
    RuntimeMode,
    SchedulerAction,
    SubmissionOutcome,
)


class RuntimeCapabilities(ContractModel):
    run_id: str
    mode: RuntimeMode
    release_id: str | None
    external_network_allowed: bool
    paid_ai_allowed: bool
    submission_allowed: bool
    attended: bool

    @model_validator(mode="after")
    def validate_capability_combination(self) -> RuntimeCapabilities:
        if self.mode is RuntimeMode.OFFLINE_FIXTURE and any(
            (self.external_network_allowed, self.paid_ai_allowed, self.submission_allowed)
        ):
            raise ValueError("offline fixture mode cannot grant external side effects")
        if self.mode is RuntimeMode.SHADOW and self.submission_allowed:
            raise ValueError("shadow mode cannot grant submission capability")
        if self.submission_allowed:
            if self.mode not in {RuntimeMode.PILOT, RuntimeMode.LIVE}:
                raise ValueError("submission is only possible in pilot or live mode")
            if self.release_id is None:
                raise ValueError("submission capability requires a frozen release")
        if self.mode is RuntimeMode.PILOT and not self.attended:
            raise ValueError("pilot mode must be attended")
        return self


class StateTransition(ContractModel):
    application_id: str
    from_state: ApplicationState
    to_state: ApplicationState
    reason_code: str
    evidence_ids: tuple[str, ...] = ()
    occurred_at: AwareDatetime


class SubmissionCommand(ContractModel):
    application_id: str
    attempt_id: str
    idempotency_key: Sha256
    release_sha256: Sha256
    resume_sha256: Sha256
    expected_form_signature: Sha256
    capabilities: RuntimeCapabilities


class SubmissionResult(ContractModel):
    application_id: str
    attempt_id: str
    outcome: SubmissionOutcome
    side_effect_may_have_occurred: bool
    provider_submission_id: str | None
    confirmation_evidence_ids: tuple[str, ...] = ()
    response_fingerprint: Sha256 | None
    completed_at: AwareDatetime
    diagnostic: str | None

    @model_validator(mode="after")
    def validate_outcome_evidence(self) -> SubmissionResult:
        if self.outcome is SubmissionOutcome.CONFIRMED:
            if not self.confirmation_evidence_ids:
                raise ValueError("confirmed submission requires confirmation evidence")
            if not self.side_effect_may_have_occurred:
                raise ValueError("confirmed submission must acknowledge the side effect")
        if self.outcome is SubmissionOutcome.UNCERTAIN and not self.side_effect_may_have_occurred:
            raise ValueError("uncertain outcome requires possible side effect")
        if (
            self.outcome is SubmissionOutcome.FAILED_BEFORE_SIDE_EFFECT
            and self.side_effect_may_have_occurred
        ):
            raise ValueError("pre-side-effect failure cannot claim a possible side effect")
        return self


class SchedulerLease(ContractModel):
    lease_id: str
    application_id: str
    company_id: str
    ats_kind: ATSKind
    worker_id: str
    concurrency_stage: int = Field(ge=1, le=4)
    issued_at: AwareDatetime
    expires_at: AwareDatetime

    @model_validator(mode="after")
    def expiration_follows_issue(self) -> SchedulerLease:
        if self.expires_at <= self.issued_at:
            raise ValueError("scheduler lease must expire after issue")
        return self


class GuardrailDefinition(ContractModel):
    guardrail_id: str
    guardrail_class: GuardrailClass
    stage: str
    relaxation: Literal["never", "new_release_only"]
    description: str


class CampaignHealth(ContractModel):
    sample_size: NonNegativeInt
    browser_failure_rate: Score
    changed_form_rate: Score
    submission_uncertain_count: NonNegativeInt
    duplicate_risk_detected: bool
    incorrect_sensitive_answer_detected: bool
    release_hash_drift_detected: bool
    paid_budget_hard_stop_reached: bool


class SchedulerDecision(ContractModel):
    action: SchedulerAction
    active_browser_workers: PositiveInt
    active_submission_workers: PositiveInt
    reason_codes: tuple[str, ...]


class CostLedgerSnapshot(ContractModel):
    total_spent_usd: Decimal = Field(ge=0)
    stage_spent_usd: dict[str, Decimal]
    hard_stop_usd: Decimal = Field(gt=0)
