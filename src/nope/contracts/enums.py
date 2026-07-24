from __future__ import annotations

from enum import StrEnum


class RuntimeMode(StrEnum):
    OFFLINE_FIXTURE = "offline_fixture"
    SHADOW = "shadow"
    PILOT = "pilot"
    LIVE = "live"


class OpportunityKind(StrEnum):
    JOB = "job"
    SPECULATIVE_OUTREACH = "speculative_outreach"


class ATSKind(StrEnum):
    ASHBY = "ashby"
    GREENHOUSE = "greenhouse"
    LEVER = "lever"
    GENERIC = "generic"
    UNKNOWN = "unknown"


class CaptchaState(StrEnum):
    NONE = "none"
    PASSIVE_PRESENT = "passive_present"
    TOKEN_READY = "token_ready"
    INTERACTIVE_REQUIRED = "interactive_required"
    VERIFICATION_FAILED = "verification_failed"

    @property
    def blocking(self) -> bool:
        return self in {
            CaptchaState.INTERACTIVE_REQUIRED,
            CaptchaState.VERIFICATION_FAILED,
        }


class EligibilityOutcome(StrEnum):
    REJECT_HARD = "reject_hard"
    REJECT_LOW_VALUE = "reject_low_value"
    ELIGIBLE = "eligible"
    ELIGIBLE_STRETCH = "eligible_stretch"
    RESEARCH_REQUIRED = "research_required"


class FitTier(StrEnum):
    A = "A"
    B = "B"
    C = "C"
    REJECT = "reject"


class AnswerDecision(StrEnum):
    USE = "use"
    REWRITE = "rewrite"
    SKIP_APPLICATION = "skip_application"


class ReleaseState(StrEnum):
    DRAFT = "draft"
    POLICY_FROZEN = "policy_frozen"
    PILOT_IN_PROGRESS = "pilot_in_progress"
    PILOT_APPROVED = "pilot_approved"
    INVALIDATED = "invalidated"
    RETIRED = "retired"


class ReleaseGateKind(StrEnum):
    SHADOW = "shadow"
    PILOT = "pilot"
    RAMP = "ramp"


class SubmissionOutcome(StrEnum):
    CONFIRMED = "confirmed"
    FAILED_BEFORE_SIDE_EFFECT = "failed_before_side_effect"
    UNCERTAIN = "uncertain"
    DENIED = "denied"
    EMAIL_VERIFICATION_REQUIRED = "email_verification_required"


class GuardrailClass(StrEnum):
    IMMUTABLE_SAFETY = "immutable_safety"
    FROZEN_POLICY = "frozen_policy"
    QUALITY_THRESHOLD = "quality_threshold"
    ADAPTER_CAPABILITY = "adapter_capability"
    EVIDENCE_GAP = "evidence_gap"
    TRANSIENT_INFRASTRUCTURE = "transient_infrastructure"
    BUDGET = "budget"


class GuardrailReasonCode(StrEnum):
    ANSWER_UNSUPPORTED_CLAIM = "ANSWER_UNSUPPORTED_CLAIM"
    ANSWER_UNVERIFIED_FACT = "ANSWER_UNVERIFIED_FACT"
    VOICE_SCORE_BELOW_POLICY = "VOICE_SCORE_BELOW_POLICY"
    RELEVANCE_SCORE_BELOW_POLICY = "RELEVANCE_SCORE_BELOW_POLICY"
    SIMILARITY_ABOVE_POLICY = "SIMILARITY_ABOVE_POLICY"
    MAPPING_CONFIDENCE_BELOW_POLICY = "MAPPING_CONFIDENCE_BELOW_POLICY"
    REQUIRED_FIELD_UNKNOWN = "REQUIRED_FIELD_UNKNOWN"
    SENSITIVE_POLICY_VALUE_MISSING = "SENSITIVE_POLICY_VALUE_MISSING"
    FORM_SIGNATURE_CHANGED = "FORM_SIGNATURE_CHANGED"
    WIDGET_UNSUPPORTED = "WIDGET_UNSUPPORTED"
    FILL_VALIDATION_REJECTED = "FILL_VALIDATION_REJECTED"
    CAPTCHA_DETECTED = "CAPTCHA_DETECTED"
    LOGIN_REQUIRED = "LOGIN_REQUIRED"
    MODEL_OUTPUT_INVALID = "MODEL_OUTPUT_INVALID"
    BUDGET_HARD_STOP = "BUDGET_HARD_STOP"
    CAPABILITY_DENIED = "CAPABILITY_DENIED"
    DUPLICATE_RISK_DETECTED = "DUPLICATE_RISK_DETECTED"
    SUBMISSION_CONFIRMED = "SUBMISSION_CONFIRMED"
    SUBMISSION_FAILED_BEFORE_SIDE_EFFECT = "SUBMISSION_FAILED_BEFORE_SIDE_EFFECT"
    SUBMISSION_UNCERTAIN = "SUBMISSION_UNCERTAIN"


class ClaimType(StrEnum):
    CANDIDATE_FACT = "candidate_fact"
    COMPANY_FACT = "company_fact"
    INTERPRETATION = "interpretation"
    MOTIVATION = "motivation"


class SchedulerAction(StrEnum):
    CONTINUE = "continue"
    REDUCE_WORKERS = "reduce_workers"
    STOP_CAMPAIGN = "stop_campaign"


class ApplicationState(StrEnum):
    DISCOVERED = "discovered"
    PARSED = "parsed"
    FILTERED = "filtered"
    RESEARCHED = "researched"
    SCORED = "scored"
    WRITING_READY = "writing_ready"
    FORM_OPENED = "form_opened"
    FORM_MAPPED = "form_mapped"
    ANSWERS_PREPARED = "answers_prepared"
    PACKAGE_FROZEN = "package_frozen"
    SUBMISSION_FORM_OPENED = "submission_form_opened"
    FORM_REVALIDATED = "form_revalidated"
    FORM_FILLED = "form_filled"
    POLICY_VALIDATED = "policy_validated"
    SUBMITTING = "submitting"
    VERIFICATION_REQUESTED = "verification_requested"
    EMAIL_VERIFICATION_REQUIRED = "email_verification_required"
    EMAIL_CODE_WAITING = "email_code_waiting"
    EMAIL_CODE_RECEIVED = "email_code_received"
    EMAIL_CODE_ENTERED = "email_code_entered"
    EMAIL_VERIFICATION_READY = "email_verification_ready"
    EMAIL_VERIFICATION_FAILED = "email_verification_failed"
    FINAL_SUBMITTING = "final_submitting"
    SUBMITTED = "submitted"
    CONFIRMATION_CAPTURED = "confirmation_captured"
    REJECTED_HARD = "rejected_hard"
    REJECTED_LOW_VALUE = "rejected_low_value"
    SKIPPED_LOW_SCORE = "skipped_low_score"
    SKIPPED_ANSWER_GUARDRAIL = "skipped_answer_guardrail"
    SKIPPED_MAPPING_LOW_CONFIDENCE = "skipped_mapping_low_confidence"
    SKIPPED_FILL_VALIDATION = "skipped_fill_validation"
    SKIPPED_UNKNOWN_REQUIRED_FIELD = "skipped_unknown_required_field"
    SKIPPED_CAPTCHA = "skipped_captcha"
    SKIPPED_LOGIN_REQUIRED = "skipped_login_required"
    SKIPPED_SENSITIVE_POLICY_GAP = "skipped_sensitive_policy_gap"
    SKIPPED_CHANGED_FORM = "skipped_changed_form"
    SKIPPED_UNSUPPORTED_ATS = "skipped_unsupported_ats"
    SKIPPED_RELEASE_INVALID = "skipped_release_invalid"
    SKIPPED_BUDGET_EXHAUSTED = "skipped_budget_exhausted"
    SUBMISSION_FAILED = "submission_failed"
    SUBMISSION_UNCERTAIN = "submission_uncertain"
    OUTREACH_ONLY = "outreach_only"
