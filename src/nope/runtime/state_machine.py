from __future__ import annotations

from datetime import datetime

from nope.contracts.enums import ApplicationState
from nope.contracts.runtime import StateTransition


class InvalidTransitionError(ValueError):
    """Raised when code attempts a transition outside the frozen state graph."""


TERMINAL_STATES = frozenset(
    {
        ApplicationState.CONFIRMATION_CAPTURED,
        ApplicationState.REJECTED_HARD,
        ApplicationState.REJECTED_LOW_VALUE,
        ApplicationState.SKIPPED_LOW_SCORE,
        ApplicationState.SKIPPED_ANSWER_GUARDRAIL,
        ApplicationState.SKIPPED_MAPPING_LOW_CONFIDENCE,
        ApplicationState.SKIPPED_FILL_VALIDATION,
        ApplicationState.SKIPPED_UNKNOWN_REQUIRED_FIELD,
        ApplicationState.SKIPPED_CAPTCHA,
        ApplicationState.SKIPPED_LOGIN_REQUIRED,
        ApplicationState.SKIPPED_SENSITIVE_POLICY_GAP,
        ApplicationState.SKIPPED_CHANGED_FORM,
        ApplicationState.SKIPPED_UNSUPPORTED_ATS,
        ApplicationState.SKIPPED_RELEASE_INVALID,
        ApplicationState.SKIPPED_BUDGET_EXHAUSTED,
        ApplicationState.SUBMISSION_FAILED,
        ApplicationState.SUBMISSION_UNCERTAIN,
        ApplicationState.EMAIL_VERIFICATION_FAILED,
        ApplicationState.OUTREACH_ONLY,
    }
)

_COMMON_PRE_SUBMISSION_SKIPS = {
    ApplicationState.SKIPPED_RELEASE_INVALID,
    ApplicationState.SKIPPED_BUDGET_EXHAUSTED,
}

ALLOWED_TRANSITIONS: dict[ApplicationState, frozenset[ApplicationState]] = {
    ApplicationState.DISCOVERED: frozenset({ApplicationState.PARSED}),
    ApplicationState.PARSED: frozenset(
        {
            ApplicationState.FILTERED,
            ApplicationState.REJECTED_HARD,
            ApplicationState.REJECTED_LOW_VALUE,
            ApplicationState.OUTREACH_ONLY,
        }
    ),
    ApplicationState.FILTERED: frozenset(
        {ApplicationState.RESEARCHED, *_COMMON_PRE_SUBMISSION_SKIPS}
    ),
    ApplicationState.RESEARCHED: frozenset(
        {ApplicationState.SCORED, *_COMMON_PRE_SUBMISSION_SKIPS}
    ),
    ApplicationState.SCORED: frozenset(
        {
            ApplicationState.WRITING_READY,
            ApplicationState.SKIPPED_LOW_SCORE,
            *_COMMON_PRE_SUBMISSION_SKIPS,
        }
    ),
    ApplicationState.WRITING_READY: frozenset(
        {
            ApplicationState.FORM_OPENED,
            ApplicationState.SKIPPED_UNSUPPORTED_ATS,
            *_COMMON_PRE_SUBMISSION_SKIPS,
        }
    ),
    ApplicationState.FORM_OPENED: frozenset(
        {
            ApplicationState.FORM_MAPPED,
            ApplicationState.SKIPPED_MAPPING_LOW_CONFIDENCE,
            ApplicationState.SKIPPED_CAPTCHA,
            ApplicationState.SKIPPED_LOGIN_REQUIRED,
            ApplicationState.SKIPPED_CHANGED_FORM,
            ApplicationState.SKIPPED_UNSUPPORTED_ATS,
        }
    ),
    ApplicationState.FORM_MAPPED: frozenset(
        {
            ApplicationState.ANSWERS_PREPARED,
            ApplicationState.SKIPPED_ANSWER_GUARDRAIL,
            ApplicationState.SKIPPED_UNKNOWN_REQUIRED_FIELD,
            ApplicationState.SKIPPED_SENSITIVE_POLICY_GAP,
            *_COMMON_PRE_SUBMISSION_SKIPS,
        }
    ),
    ApplicationState.ANSWERS_PREPARED: frozenset(
        {ApplicationState.PACKAGE_FROZEN, *_COMMON_PRE_SUBMISSION_SKIPS}
    ),
    ApplicationState.PACKAGE_FROZEN: frozenset(
        {
            ApplicationState.SUBMISSION_FORM_OPENED,
            ApplicationState.SKIPPED_CHANGED_FORM,
            ApplicationState.SKIPPED_UNSUPPORTED_ATS,
            *_COMMON_PRE_SUBMISSION_SKIPS,
        }
    ),
    ApplicationState.SUBMISSION_FORM_OPENED: frozenset(
        {
            ApplicationState.FORM_REVALIDATED,
            ApplicationState.SKIPPED_CAPTCHA,
            ApplicationState.SKIPPED_LOGIN_REQUIRED,
            ApplicationState.SKIPPED_CHANGED_FORM,
            ApplicationState.SKIPPED_UNSUPPORTED_ATS,
        }
    ),
    ApplicationState.FORM_REVALIDATED: frozenset(
        {
            ApplicationState.FORM_FILLED,
            ApplicationState.SKIPPED_FILL_VALIDATION,
            ApplicationState.SKIPPED_UNKNOWN_REQUIRED_FIELD,
            ApplicationState.SKIPPED_CHANGED_FORM,
        }
    ),
    ApplicationState.FORM_FILLED: frozenset(
        {
            ApplicationState.POLICY_VALIDATED,
            ApplicationState.SKIPPED_CAPTCHA,
            ApplicationState.SKIPPED_SENSITIVE_POLICY_GAP,
            ApplicationState.SKIPPED_CHANGED_FORM,
            ApplicationState.SKIPPED_RELEASE_INVALID,
        }
    ),
    ApplicationState.POLICY_VALIDATED: frozenset(
        {
            ApplicationState.SUBMITTING,
            ApplicationState.SKIPPED_RELEASE_INVALID,
        }
    ),
    ApplicationState.SUBMITTING: frozenset(
        {
            ApplicationState.SUBMITTED,
            ApplicationState.SUBMISSION_FAILED,
            ApplicationState.SUBMISSION_UNCERTAIN,
            ApplicationState.VERIFICATION_REQUESTED,
        }
    ),
    ApplicationState.VERIFICATION_REQUESTED: frozenset(
        {ApplicationState.EMAIL_VERIFICATION_REQUIRED}
    ),
    ApplicationState.EMAIL_VERIFICATION_REQUIRED: frozenset(
        {
            ApplicationState.EMAIL_CODE_WAITING,
            ApplicationState.EMAIL_VERIFICATION_FAILED,
        }
    ),
    ApplicationState.EMAIL_CODE_WAITING: frozenset(
        {
            ApplicationState.EMAIL_CODE_RECEIVED,
            ApplicationState.EMAIL_VERIFICATION_FAILED,
        }
    ),
    ApplicationState.EMAIL_CODE_RECEIVED: frozenset(
        {
            ApplicationState.EMAIL_CODE_ENTERED,
            ApplicationState.EMAIL_VERIFICATION_FAILED,
        }
    ),
    ApplicationState.EMAIL_CODE_ENTERED: frozenset(
        {
            ApplicationState.EMAIL_VERIFICATION_READY,
            ApplicationState.EMAIL_VERIFICATION_FAILED,
        }
    ),
    ApplicationState.EMAIL_VERIFICATION_READY: frozenset(
        {
            ApplicationState.FINAL_SUBMITTING,
            ApplicationState.EMAIL_VERIFICATION_FAILED,
        }
    ),
    ApplicationState.FINAL_SUBMITTING: frozenset(
        {
            ApplicationState.SUBMITTING,
            ApplicationState.EMAIL_VERIFICATION_FAILED,
        }
    ),
    ApplicationState.SUBMITTED: frozenset(
        {
            ApplicationState.CONFIRMATION_CAPTURED,
            ApplicationState.SUBMISSION_UNCERTAIN,
        }
    ),
}


def can_transition(from_state: ApplicationState, to_state: ApplicationState) -> bool:
    if from_state in TERMINAL_STATES:
        return False
    return to_state in ALLOWED_TRANSITIONS.get(from_state, frozenset())


def make_transition(
    *,
    application_id: str,
    from_state: ApplicationState,
    to_state: ApplicationState,
    reason_code: str,
    occurred_at: datetime,
    evidence_ids: tuple[str, ...] = (),
) -> StateTransition:
    if not can_transition(from_state, to_state):
        detail = f"transition {from_state.value} -> {to_state.value} is forbidden"
        raise InvalidTransitionError(detail)
    return StateTransition(
        application_id=application_id,
        from_state=from_state,
        to_state=to_state,
        reason_code=reason_code,
        evidence_ids=evidence_ids,
        occurred_at=occurred_at,
    )
