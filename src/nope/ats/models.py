from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from nope.contracts.base import ContractModel, JsonPayload, Sha256
from nope.contracts.enums import CaptchaState
from nope.contracts.forms import FieldMapping, FormMap, PreparedApplicationPackage
from nope.contracts.writing import ProposedResponse


class ObservedOption(ContractModel):
    value: str
    label: str


class ObservedField(ContractModel):
    stable_key: str
    locator_key: str
    label: str
    help_text: str | None = None
    kind: Literal[
        "text",
        "email",
        "tel",
        "textarea",
        "select",
        "combobox",
        "radio",
        "checkbox",
        "file",
        "hidden",
        "unsupported",
    ]
    required: bool
    visible: bool = True
    disabled: bool = False
    options: tuple[ObservedOption, ...] = ()


class FormSnapshot(ContractModel):
    final_url: str
    form_locator: str
    fields: tuple[ObservedField, ...]
    page_text: str = ""
    iframe_urls: tuple[str, ...] = ()
    submit_locator: str | None = None
    role_active: bool = True
    captcha_state: CaptchaState | None = None
    captcha_provider: str | None = None
    captcha_visible: bool = False
    captcha_token_present: bool = False
    captcha_evidence: JsonPayload = Field(default_factory=dict)


class FillBinding(ContractModel):
    mapping: FieldMapping
    response: ProposedResponse
    upload_path: str | None = None
    upload_sha256: Sha256 | None = None

    @model_validator(mode="after")
    def validate_upload_pair(self) -> FillBinding:
        if (self.upload_path is None) is not (self.upload_sha256 is None):
            raise ValueError("upload path and hash must be supplied together")
        if self.upload_path is not None and not Path(self.upload_path).is_absolute():
            raise ValueError("upload paths must be absolute")
        return self


class FrozenFillPlan(ContractModel):
    package: PreparedApplicationPackage
    form_map: FormMap
    bindings: tuple[FillBinding, ...]

    @model_validator(mode="after")
    def validate_references(self) -> FrozenFillPlan:
        if self.package.application_id != self.form_map.application_id:
            raise ValueError("package and form map application IDs must match")
        if self.package.inspected_form_signature != self.form_map.form_signature:
            raise ValueError("package and form map signatures must match")
        if tuple(question.question_id for question in self.form_map.questions) != (
            self.package.question_ids
        ):
            raise ValueError("package question IDs must preserve the inspected inventory")

        mapping_ids = {mapping.mapping_id for mapping in self.form_map.mappings}
        question_ids = {question.question_id for question in self.form_map.questions}
        bound_questions: set[str] = set()
        for binding in self.bindings:
            if binding.mapping.mapping_id not in mapping_ids:
                raise ValueError("fill binding references a mapping outside the frozen form map")
            if binding.response.application_id != self.package.application_id:
                raise ValueError("fill response belongs to another application")
            if binding.response.question_id != binding.mapping.question_id:
                raise ValueError("fill response and mapping question IDs must match")
            if binding.response.question_id not in question_ids:
                raise ValueError("fill response references an unknown question")
            if binding.response.question_id in bound_questions:
                raise ValueError("a frozen question can have at most one fill binding")
            if binding.mapping.answer_id not in self.package.selected_answer_ids:
                raise ValueError("mapping answer is not selected by the frozen package")
            bound_questions.add(binding.response.question_id)
        return self


class FieldWriteResult(ContractModel):
    accepted: bool
    validation_message: str | None = None


class SubmissionClickObservation(ContractModel):
    click_started: bool
    response_status: int | None = None
    response_url: str | None = None
    provider_submission_id: str | None = None
    confirmation_text: str | None = None
    final_url: str | None = None
    response_body: str | None = None
    diagnostic: str | None = None
    email_verification_required: bool = False
    verification_present_before_click: bool = False
    verification_segment_count: int = Field(default=0, ge=0)
    verification_segments_populated: int = Field(default=0, ge=0)
    verification_submit_enabled: bool | None = None
    verification_error_text: str | None = None

    @model_validator(mode="after")
    def validate_verification_occupancy(self) -> SubmissionClickObservation:
        if self.verification_segments_populated > self.verification_segment_count:
            raise ValueError("populated verification segments cannot exceed segment count")
        return self


class FailureArtifact(ContractModel):
    proposed_response: ProposedResponse
    observed_value: JsonPayload
    required_value: JsonPayload
