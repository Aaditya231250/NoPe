from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from nope.contracts.enums import EligibilityOutcome
from nope.eligibility import EligibilityContext, evaluate_eligibility
from nope.policy.models import EligibilityPolicy, LocationPolicy
from nope.policy.reasons import EligibilityReasonCode

from .conftest import make_job

pytestmark = pytest.mark.offline

POLICY_HASH = "a" * 64
NOW = datetime(2026, 7, 22, 12, tzinfo=UTC)


def decide(
    policy: EligibilityPolicy,
    **job_overrides: object,
) -> tuple[EligibilityOutcome, set[str]]:
    decision = evaluate_eligibility(
        job=make_job(**job_overrides),
        context=EligibilityContext(),
        policy=policy,
        policy_sha256=POLICY_HASH,
        decided_at=NOW,
    )
    return decision.outcome, {reason.rule_id for reason in decision.reasons}


def test_india_authorization_is_explicitly_eligible(
    eligibility_policy: EligibilityPolicy,
) -> None:
    outcome, reasons = decide(eligibility_policy, country="Bengaluru, India")

    assert outcome is EligibilityOutcome.ELIGIBLE
    assert EligibilityReasonCode.AUTHORIZATION_CONFIRMED.value in reasons


def test_role_taxonomy_normalizes_deterministic_parser_aliases(
    eligibility_policy: EligibilityPolicy,
) -> None:
    outcome, _ = decide(eligibility_policy, role_family="Software Engineer")

    assert outcome is EligibilityOutcome.ELIGIBLE


@pytest.mark.parametrize("country", ["United States", "Canada", "United Kingdom"])
def test_foreign_country_with_confirmed_sponsorship_is_eligible(
    eligibility_policy: EligibilityPolicy,
    country: str,
) -> None:
    outcome, reasons = decide(eligibility_policy, country=country, sponsorship="yes")

    assert outcome is EligibilityOutcome.ELIGIBLE
    assert EligibilityReasonCode.SPONSORSHIP_CONFIRMED.value in reasons


@pytest.mark.parametrize("country", ["United States", "Canada", "United Kingdom"])
def test_foreign_country_without_sponsorship_is_hard_rejected(
    eligibility_policy: EligibilityPolicy,
    country: str,
) -> None:
    outcome, reasons = decide(eligibility_policy, country=country, sponsorship="no")

    assert outcome is EligibilityOutcome.REJECT_HARD
    assert EligibilityReasonCode.SPONSORSHIP_UNAVAILABLE.value in reasons


@pytest.mark.parametrize("country", ["United States", "Canada", "United Kingdom"])
def test_foreign_country_with_unknown_sponsorship_requires_research(
    eligibility_policy: EligibilityPolicy,
    country: str,
) -> None:
    outcome, reasons = decide(eligibility_policy, country=country, sponsorship=None)

    assert outcome is EligibilityOutcome.RESEARCH_REQUIRED
    assert EligibilityReasonCode.SPONSORSHIP_UNKNOWN.value in reasons


def test_indian_citizenship_never_implies_singapore_authorization(
    eligibility_policy: EligibilityPolicy,
) -> None:
    outcome, reasons = decide(eligibility_policy, country="Singapore", sponsorship="yes")

    assert outcome is EligibilityOutcome.RESEARCH_REQUIRED
    assert EligibilityReasonCode.AUTHORIZATION_POLICY_MISSING.value in reasons


@pytest.mark.parametrize(
    ("requested", "expected"),
    [
        (Decimal("2"), EligibilityOutcome.ELIGIBLE),
        (Decimal("3"), EligibilityOutcome.ELIGIBLE_STRETCH),
        (Decimal("4"), EligibilityOutcome.REJECT_HARD),
    ],
)
def test_experience_ceiling_and_tier_a_stretch(
    eligibility_policy: EligibilityPolicy,
    requested: Decimal,
    expected: EligibilityOutcome,
) -> None:
    outcome, _ = decide(eligibility_policy, experience=requested)

    assert outcome is expected


def test_low_confidence_experience_cannot_hard_reject(
    eligibility_policy: EligibilityPolicy,
) -> None:
    outcome, reasons = decide(
        eligibility_policy,
        experience=Decimal("8"),
        experience_confidence=0.89,
    )

    assert outcome is EligibilityOutcome.RESEARCH_REQUIRED
    assert EligibilityReasonCode.EXPERIENCE_UNCERTAIN.value in reasons


def test_graduation_range_includes_intermediate_candidate_year(
    eligibility_policy: EligibilityPolicy,
) -> None:
    outcome, _ = decide(eligibility_policy, graduation_window="Graduating 2026-2028")

    assert outcome is EligibilityOutcome.ELIGIBLE


def test_company_cap_five_is_a_hard_rejection(
    eligibility_policy: EligibilityPolicy,
) -> None:
    decision = evaluate_eligibility(
        job=make_job(),
        context=EligibilityContext(applications_at_company=5),
        policy=eligibility_policy,
        policy_sha256=POLICY_HASH,
        decided_at=NOW,
    )

    assert decision.outcome is EligibilityOutcome.REJECT_HARD
    reason = next(
        reason
        for reason in decision.reasons
        if reason.rule_id == EligibilityReasonCode.COMPANY_CAP_REACHED.value
    )
    assert reason.observed_value == 5
    assert reason.policy_value == 5
    assert reason.hard is True


def test_low_confidence_closed_status_requires_research(
    eligibility_policy: EligibilityPolicy,
) -> None:
    outcome, reasons = decide(
        eligibility_policy,
        status="closed",
        status_confidence=0.75,
    )

    assert outcome is EligibilityOutcome.RESEARCH_REQUIRED
    assert EligibilityReasonCode.ROLE_STATUS_UNCERTAIN.value in reasons


def test_low_confidence_location_never_drives_an_accept_or_reject(
    eligibility_policy: EligibilityPolicy,
) -> None:
    outcome, reasons = decide(eligibility_policy, parser_confidence=0.49)

    assert outcome is EligibilityOutcome.RESEARCH_REQUIRED
    assert EligibilityReasonCode.LOCATION_UNRESOLVED.value in reasons


def test_mandatory_us_citizenship_is_not_satisfied_by_indian_citizenship(
    eligibility_policy: EligibilityPolicy,
) -> None:
    outcome, reasons = decide(
        eligibility_policy,
        country="United States",
        sponsorship="yes",
        authorization_text="U.S. citizenship required",
    )

    assert outcome is EligibilityOutcome.REJECT_HARD
    assert EligibilityReasonCode.CITIZENSHIP_OR_CLEARANCE_UNAVAILABLE.value in reasons


def test_current_us_authorization_requirement_overrides_sponsorship_field(
    eligibility_policy: EligibilityPolicy,
) -> None:
    outcome, reasons = decide(
        eligibility_policy,
        country="United States",
        sponsorship="yes",
        authorization_text="Must already be authorized to work without sponsorship",
    )

    assert outcome is EligibilityOutcome.REJECT_HARD
    assert EligibilityReasonCode.AUTHORIZATION_REQUIREMENT_UNMET.value in reasons


def test_unrecognized_legal_authorization_text_fails_to_research(
    eligibility_policy: EligibilityPolicy,
) -> None:
    outcome, reasons = decide(
        eligibility_policy,
        country="United States",
        sponsorship="yes",
        authorization_text="Special visa conditions apply",
    )

    assert outcome is EligibilityOutcome.RESEARCH_REQUIRED
    assert EligibilityReasonCode.AUTHORIZATION_TEXT_UNRESOLVED.value in reasons


def test_other_foreign_citizenship_requirements_are_also_country_specific(
    eligibility_policy: EligibilityPolicy,
) -> None:
    outcome, reasons = decide(
        eligibility_policy,
        country="Canada",
        sponsorship="yes",
        authorization_text="Canadian citizenship required",
    )

    assert outcome is EligibilityOutcome.REJECT_HARD
    assert EligibilityReasonCode.CITIZENSHIP_OR_CLEARANCE_UNAVAILABLE.value in reasons


def test_disabled_remote_from_india_policy_is_low_value(
    eligibility_policy: EligibilityPolicy,
) -> None:
    restricted_location = LocationPolicy(
        willing_to_relocate=True,
        allowed_countries=eligibility_policy.location.allowed_countries,
        prohibited_countries=eligibility_policy.location.prohibited_countries,
        remote_from_india_allowed=False,
        on_site_allowed=True,
        hybrid_allowed=True,
    )
    restricted_policy = eligibility_policy.model_copy(update={"location": restricted_location})

    outcome, reasons = decide(
        restricted_policy,
        country="India",
        remote_policy="remote",
    )

    assert outcome is EligibilityOutcome.REJECT_LOW_VALUE
    assert EligibilityReasonCode.WORK_ARRANGEMENT_NOT_ALLOWED.value in reasons


def test_decision_id_is_deterministic(eligibility_policy: EligibilityPolicy) -> None:
    kwargs = {
        "job": make_job(),
        "context": EligibilityContext(),
        "policy": eligibility_policy,
        "policy_sha256": POLICY_HASH,
        "decided_at": NOW,
    }

    first = evaluate_eligibility(**kwargs)
    second = evaluate_eligibility(**kwargs)

    assert first.decision_id == second.decision_id
