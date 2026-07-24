from __future__ import annotations

from typing import Literal

from pydantic import AwareDatetime, Field, model_validator

from nope.contracts.base import Confidence, ContractModel, JsonPayload, Sha256
from nope.contracts.enums import ATSKind, CaptchaState


class ApplicationQuestion(ContractModel):
    question_id: str
    application_id: str
    stable_key: str
    label: str
    help_text: str | None
    kind: str
    required: bool
    options: tuple[str, ...] = ()
    semantic_key: str | None
    sensitive: bool
    form_signature: Sha256


class FieldMapping(ContractModel):
    mapping_id: str
    question_id: str
    locator_key: str
    semantic_key: str
    source: Literal["deterministic", "model", "autonomy"]
    confidence: Confidence
    answer_id: str | None


class FormMap(ContractModel):
    application_id: str
    ats_kind: ATSKind
    form_signature: Sha256
    questions: tuple[ApplicationQuestion, ...]
    mappings: tuple[FieldMapping, ...]
    unknown_required_question_ids: tuple[str, ...] = ()
    captcha_detected: bool = False
    captcha_state: CaptchaState = CaptchaState.NONE
    captcha_provider: str | None = None
    captcha_visible: bool = False
    captcha_token_present: bool = False
    captcha_evidence: JsonPayload = Field(default_factory=dict)
    login_required: bool = False

    @model_validator(mode="after")
    def validate_question_references(self) -> FormMap:
        question_ids = tuple(question.question_id for question in self.questions)
        if len(set(question_ids)) != len(question_ids):
            raise ValueError("form question IDs must be unique")
        if any(question.form_signature != self.form_signature for question in self.questions):
            raise ValueError("every question must share the form map signature")
        mapped_ids = tuple(mapping.question_id for mapping in self.mappings)
        if len(set(mapped_ids)) != len(mapped_ids):
            raise ValueError("a question can have at most one selected mapping")
        if not set(mapped_ids).issubset(question_ids):
            raise ValueError("mapping references an unknown form question")
        if not set(self.unknown_required_question_ids).issubset(question_ids):
            raise ValueError("unknown-required list references an unknown question")
        return self


class FormFillAttempt(ContractModel):
    fill_attempt_id: str
    application_id: str
    question_id: str
    mapping_id: str
    response_id: str
    browser_run_id: str
    result: Literal["filled", "validation_rejected", "locator_missing", "widget_unsupported"]
    validation_message: str | None
    locator_signature: Sha256
    form_signature_before: Sha256
    form_signature_after: Sha256
    attempted_at: AwareDatetime


class PreparedApplicationPackage(ContractModel):
    package_id: str
    application_id: str
    job_id: str
    release_sha256: Sha256
    resume_sha256: Sha256
    policy_sha256: Sha256
    evidence_bundle_sha256: Sha256
    inspected_form_signature: Sha256
    question_ids: tuple[str, ...]
    selected_answer_ids: tuple[str, ...]
    package_sha256: Sha256
    prepared_at: AwareDatetime
    expires_at: AwareDatetime

    @model_validator(mode="after")
    def expiration_follows_preparation(self) -> PreparedApplicationPackage:
        if self.expires_at <= self.prepared_at:
            raise ValueError("application package must expire after it is prepared")
        return self


class FieldAttemptBundle(ContractModel):
    mappings: tuple[FieldMapping, ...]
    fill_attempts: tuple[FormFillAttempt, ...]
    diagnostic: JsonPayload | None = None
