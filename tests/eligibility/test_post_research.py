from __future__ import annotations

from datetime import UTC, datetime

import pytest

from nope.contracts.eligibility import EligibilityDecision, EligibilityReason
from nope.contracts.enums import EligibilityOutcome, FitTier
from nope.eligibility.post_research import resolve_sponsorship_after_research
from nope.policy.models import AuthorizationPolicy
from nope.policy.reasons import EligibilityReasonCode

pytestmark = pytest.mark.offline

NOW = datetime(2026, 7, 22, tzinfo=UTC)
SHA = "d" * 64


@pytest.fixture
def authorization_policy() -> AuthorizationPolicy:
    return AuthorizationPolicy(
        citizenships=frozenset({"India"}),
        current_work_authorization_by_country={"India": True, "United States": False},
        requires_sponsorship_by_country={"India": False, "United States": True},
        allow_apply_when_sponsorship_unknown=True,
        sponsorship_unknown_allowed_tiers=frozenset({FitTier.A, FitTier.B}),
    )


def research_decision(*reason_codes: EligibilityReasonCode) -> EligibilityDecision:
    reasons = tuple(
        EligibilityReason(
            rule_id=code.value,
            message=code.value,
            observed_value="unknown",
            policy_value="required",
            evidence_ids=("evidence-1",),
            confidence=0.8,
            hard=False,
        )
        for code in reason_codes
    )
    return EligibilityDecision(
        decision_id="initial-decision",
        job_id="job-1",
        outcome=EligibilityOutcome.RESEARCH_REQUIRED,
        reasons=reasons,
        policy_sha256=SHA,
        decided_at=NOW,
    )


@pytest.mark.parametrize("tier", [FitTier.A, FitTier.B])
def test_sponsorship_only_unknown_can_be_admitted_for_a_or_b(
    tier: FitTier,
    authorization_policy: AuthorizationPolicy,
) -> None:
    resolved = resolve_sponsorship_after_research(
        decision=research_decision(EligibilityReasonCode.SPONSORSHIP_UNKNOWN),
        research_exhausted=True,
        provisional_fit_tier=tier,
        authorization_policy=authorization_policy,
        decided_at=NOW,
    )

    assert resolved.outcome is EligibilityOutcome.ELIGIBLE
    assert resolved.reasons[-1].rule_id == (
        EligibilityReasonCode.SPONSORSHIP_UNKNOWN_ALLOWED_BY_TIER.value
    )


def test_tier_c_sponsorship_unknown_is_low_value(
    authorization_policy: AuthorizationPolicy,
) -> None:
    resolved = resolve_sponsorship_after_research(
        decision=research_decision(EligibilityReasonCode.SPONSORSHIP_UNKNOWN),
        research_exhausted=True,
        provisional_fit_tier=FitTier.C,
        authorization_policy=authorization_policy,
        decided_at=NOW,
    )

    assert resolved.outcome is EligibilityOutcome.REJECT_LOW_VALUE


def test_other_legal_unknowns_cannot_use_sponsorship_exception(
    authorization_policy: AuthorizationPolicy,
) -> None:
    decision = research_decision(
        EligibilityReasonCode.SPONSORSHIP_UNKNOWN,
        EligibilityReasonCode.AUTHORIZATION_TEXT_UNRESOLVED,
    )
    resolved = resolve_sponsorship_after_research(
        decision=decision,
        research_exhausted=True,
        provisional_fit_tier=FitTier.A,
        authorization_policy=authorization_policy,
        decided_at=NOW,
    )

    assert resolved is decision


def test_exception_cannot_run_before_research_is_exhausted(
    authorization_policy: AuthorizationPolicy,
) -> None:
    decision = research_decision(EligibilityReasonCode.SPONSORSHIP_UNKNOWN)
    resolved = resolve_sponsorship_after_research(
        decision=decision,
        research_exhausted=False,
        provisional_fit_tier=FitTier.A,
        authorization_policy=authorization_policy,
        decided_at=NOW,
    )

    assert resolved is decision
