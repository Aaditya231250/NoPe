from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from nope.contracts.enums import ApplicationState, ATSKind, RuntimeMode, SubmissionOutcome


@dataclass(frozen=True, slots=True)
class RunRecord:
    run_id: str
    mode: RuntimeMode
    started_at: datetime
    settings_sha256: str
    process_id: int
    release_id: str | None = None
    provider_config: dict[str, Any] = field(default_factory=dict)
    capabilities: dict[str, Any] = field(default_factory=dict)
    counters: dict[str, Any] = field(default_factory=dict)
    ended_at: datetime | None = None
    result: str | None = None
    diagnostic: str | None = None


@dataclass(frozen=True, slots=True)
class ApplicationRecord:
    application_id: str
    job_id: str
    release_id: str
    current_state: ApplicationState
    resume_sha256: str
    policy_sha256: str
    idempotency_key: str
    created_at: datetime
    updated_at: datetime
    last_transition_at: datetime
    package_sha256: str | None = None
    form_signature: str | None = None
    package_artifact_path: str | None = None
    package_expires_at: datetime | None = None
    skip_failure_reason: str | None = None
    version: int = 0


@dataclass(frozen=True, slots=True)
class JobSnapshotRecord:
    snapshot_id: str
    job_id: str
    source_url: str
    retrieved_at: datetime
    content_sha256: str
    parsed_payload: dict[str, Any]
    http_metadata: dict[str, str] = field(default_factory=dict)
    raw_artifact_path: str | None = None


@dataclass(frozen=True, slots=True)
class BrowserRunRecord:
    browser_run_id: str
    application_id: str
    mode: RuntimeMode
    ats_kind: ATSKind
    start_state: ApplicationState
    started_at: datetime
    field_attempts: list[dict[str, Any]] = field(default_factory=list)
    artifact_paths: list[str] = field(default_factory=list)
    end_state: ApplicationState | None = None
    form_signature: str | None = None
    ended_at: datetime | None = None
    result: str | None = None
    error_code: str | None = None
    error_detail: str | None = None


@dataclass(frozen=True, slots=True)
class ModelCallRecord:
    model_call_id: str
    run_id: str
    provider: str
    deployment: str
    reason: str
    prompt_sha256: str
    request_sha256: str
    response_schema: str
    status: str
    input_tokens: int
    output_tokens: int
    estimated_cost_microusd: int
    cached: bool
    started_at: datetime
    job_id: str | None = None
    application_id: str | None = None
    completed_at: datetime | None = None
    diagnostic: str | None = None


@dataclass(frozen=True, slots=True)
class AuditEventRecord:
    event_id: str
    run_id: str
    event_type: str
    severity: str
    actor: str
    reason_code: str
    details: dict[str, Any]
    evidence_ids: tuple[str, ...]
    occurred_at: datetime
    application_id: str | None = None
    job_id: str | None = None
    prior_state: ApplicationState | None = None
    new_state: ApplicationState | None = None


@dataclass(frozen=True, slots=True)
class SubmissionIntent:
    attempt_id: str
    application_id: str
    idempotency_key: str
    release_sha256: str
    resume_sha256: str
    form_signature: str
    started_at: datetime


@dataclass(frozen=True, slots=True)
class SubmissionReceiptRecord:
    receipt_id: str
    application_id: str
    attempt_id: str
    confirmation_kind: str
    evidence_ids: tuple[str, ...]
    confirmed_at: datetime
    provider_submission_id: str | None = None
    response_fingerprint: str | None = None
    artifact_path: str | None = None


RecoveryClassification = Literal["safe_before_side_effect", "uncertain_side_effect"]


@dataclass(frozen=True, slots=True)
class RecoveryAttempt:
    attempt_id: str
    application_id: str
    started_at: datetime
    side_effect_may_have_occurred: bool
    classification: RecoveryClassification


@dataclass(frozen=True, slots=True)
class FailureCluster:
    guardrail_id: str
    guardrail_class: str
    reason_code: str
    stage: str
    affected_applications: int
    evaluation_count: int
    examples: tuple[dict[str, Any], ...]


def terminal_submission_state(outcome: SubmissionOutcome) -> ApplicationState:
    if outcome is SubmissionOutcome.CONFIRMED:
        return ApplicationState.CONFIRMATION_CAPTURED
    if outcome is SubmissionOutcome.UNCERTAIN:
        return ApplicationState.SUBMISSION_UNCERTAIN
    return ApplicationState.SUBMISSION_FAILED
