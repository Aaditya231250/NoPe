from __future__ import annotations

from decimal import Decimal
from typing import Literal, TypeVar

from pydantic import AwareDatetime, BaseModel, Field

from nope.contracts.base import ContractModel, NonNegativeInt, Sha256
from nope.contracts.enums import ATSKind, CaptchaState
from nope.contracts.forms import FieldAttemptBundle, FormMap
from nope.contracts.runtime import RuntimeCapabilities

T = TypeVar("T", bound=BaseModel)


class ModelRequest(ContractModel):
    call_id: str
    run_id: str
    reason: str
    prompt: str
    prompt_sha256: Sha256
    related_job_id: str | None = None
    related_application_id: str | None = None
    capabilities: RuntimeCapabilities


class ModelUsage(ContractModel):
    input_tokens: NonNegativeInt
    output_tokens: NonNegativeInt
    estimated_cost_usd: Decimal = Field(ge=0)


class ModelResult[T](ContractModel):
    data: T
    provider: str
    deployment: str
    response_sha256: Sha256
    usage: ModelUsage
    cached: bool = False


class DestinationProvenance(ContractModel):
    kind: Literal[
        "operator_seed",
        "canonical_job",
        "canonical_company",
        "ats_redirect",
        "research_citation",
        "offline_fixture",
    ]
    source_id: str


class WebFetchRequest(ContractModel):
    request_id: str
    url: str
    purpose: str
    provenance: DestinationProvenance
    capabilities: RuntimeCapabilities


class WebFetchResult(ContractModel):
    request_id: str
    final_url: str
    status_code: int = Field(ge=100, le=599)
    body_text: str
    content_sha256: Sha256
    retrieved_at: AwareDatetime
    redirect_chain: tuple[str, ...] = ()


class WebSearchRequest(ContractModel):
    request_id: str
    query: str
    purpose: str
    capabilities: RuntimeCapabilities
    maximum_results: int = Field(gt=0, le=20)


class WebSearchHit(ContractModel):
    title: str
    url: str
    snippet: str
    source_id: str


class WebSearchResult(ContractModel):
    request_id: str
    hits: tuple[WebSearchHit, ...]
    retrieved_at: AwareDatetime


class OpenFormRequest(ContractModel):
    browser_run_id: str
    application_id: str
    url: str
    ats_kind: ATSKind
    read_only: bool
    capabilities: RuntimeCapabilities


class OpenFormResult(ContractModel):
    browser_run_id: str
    final_url: str
    role_active: bool
    login_required: bool
    captcha_detected: bool
    captcha_state: CaptchaState = CaptchaState.NONE
    captcha_provider: str | None = None
    captcha_visible: bool = False
    captcha_token_present: bool = False
    form_signature: Sha256


class InspectFormRequest(ContractModel):
    browser_run_id: str
    application_id: str
    expected_ats_kind: ATSKind


class FillFormRequest(ContractModel):
    browser_run_id: str
    application_id: str
    package_sha256: Sha256
    expected_form_signature: Sha256


class FillFormResult(ContractModel):
    browser_run_id: str
    application_id: str
    final_form_signature: Sha256
    attempts: FieldAttemptBundle
    all_required_fields_valid: bool


class ConfirmationRequest(ContractModel):
    browser_run_id: str
    application_id: str
    attempt_id: str


class ConfirmationEvidence(ContractModel):
    application_id: str
    attempt_id: str
    evidence_kind: Literal["page", "text", "ats_id", "response"]
    provider_submission_id: str | None
    evidence_sha256: Sha256
    captured_at: AwareDatetime


class FormInspectionResult(ContractModel):
    opened: OpenFormResult
    form_map: FormMap
