from __future__ import annotations

from nope.contracts.enums import GuardrailClass
from nope.contracts.runtime import GuardrailDefinition

GUARDRAIL_REASON_REGISTRY_VERSION = "1.1"


def _immutable(guardrail_id: str, stage: str, description: str) -> GuardrailDefinition:
    return GuardrailDefinition(
        guardrail_id=guardrail_id,
        guardrail_class=GuardrailClass.IMMUTABLE_SAFETY,
        stage=stage,
        relaxation="never",
        description=description,
    )


IMMUTABLE_GUARDRAILS = (
    _immutable(
        "truth.no_fabricated_candidate_claims",
        "answer_audit",
        "Candidate claims require verified candidate-fact provenance.",
    ),
    _immutable(
        "sensitive.legal_answer_verified",
        "policy_validation",
        "Work authorization and other legal answers require explicit verified facts.",
    ),
    _immutable(
        "artifact.resume_hash_matches_release",
        "package_and_submit",
        "The uploaded resume must match the frozen release hash.",
    ),
    _immutable(
        "browser.no_captcha_bypass",
        "form_open",
        "CAPTCHA detection terminates automated handling.",
    ),
    _immutable(
        "browser.no_login_automation",
        "form_open",
        "Login-gated applications are skipped rather than automated.",
    ),
    _immutable(
        "submission.no_duplicate",
        "submission",
        "A job/application idempotency key can produce at most one submission side effect.",
    ),
    _immutable(
        "submission.no_uncertain_retry",
        "submission_recovery",
        "A possibly completed submission becomes terminal uncertain and is never retried.",
    ),
    _immutable(
        "network.capability_required",
        "gateway",
        "Public network access requires an explicit runtime capability and provenance.",
    ),
    _immutable(
        "model.paid_capability_required",
        "gateway",
        "Paid model use requires an explicit runtime capability and available budget.",
    ),
    _immutable(
        "submission.capability_required",
        "gateway",
        "A form submit requires an explicit pilot/live submission capability.",
    ),
    _immutable(
        "ats.generic_submit_forbidden",
        "submission",
        "Generic ATS forms are discovery-only in V1.",
    ),
)

RELEASE_GUARDRAILS = (
    GuardrailDefinition(
        guardrail_id="quality.answer_threshold",
        guardrail_class=GuardrailClass.QUALITY_THRESHOLD,
        stage="answer_audit",
        relaxation="new_release_only",
        description="Answer quality thresholds may change only in a new reviewed release.",
    ),
    GuardrailDefinition(
        guardrail_id="quality.mapping_threshold",
        guardrail_class=GuardrailClass.QUALITY_THRESHOLD,
        stage="form_mapping",
        relaxation="new_release_only",
        description="Mapping confidence may change only in a new reviewed release.",
    ),
    GuardrailDefinition(
        guardrail_id="policy.maximum_experience",
        guardrail_class=GuardrailClass.FROZEN_POLICY,
        stage="eligibility",
        relaxation="new_release_only",
        description="Experience stretch policy is bound to the release policy hash.",
    ),
)

GUARDRAIL_REGISTRY = IMMUTABLE_GUARDRAILS + RELEASE_GUARDRAILS
GUARDRAILS_BY_ID = {guardrail.guardrail_id: guardrail for guardrail in GUARDRAIL_REGISTRY}

if len(GUARDRAILS_BY_ID) != len(GUARDRAIL_REGISTRY):
    raise RuntimeError("guardrail IDs must be unique")


def guardrail_definition(guardrail_id: str) -> GuardrailDefinition:
    try:
        return GUARDRAILS_BY_ID[guardrail_id]
    except KeyError as error:
        raise KeyError(f"unknown guardrail ID: {guardrail_id}") from error
