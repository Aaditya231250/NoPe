from __future__ import annotations

from decimal import Decimal

import pytest

from nope.contracts.enums import FitTier
from nope.policy.models import (
    AuthorizationPolicy,
    DemographicPolicy,
    SalaryPolicy,
    SensitiveFieldPolicy,
)
from nope.policy.reasons import SensitiveReasonCode
from nope.policy.sensitive_fields import (
    SensitiveFieldKind,
    SensitiveFieldRequest,
    SensitiveResolutionAction,
    resolve_sensitive_field,
)

pytestmark = pytest.mark.offline


@pytest.fixture
def sensitive_policy() -> SensitiveFieldPolicy:
    return SensitiveFieldPolicy(
        authorization=AuthorizationPolicy(
            citizenships=frozenset({"India"}),
            current_work_authorization_by_country={
                "India": True,
                "United States": False,
                "Canada": False,
                "United Kingdom": False,
            },
            requires_sponsorship_by_country={
                "India": False,
                "United States": True,
                "Canada": True,
                "United Kingdom": True,
            },
            allow_apply_when_sponsorship_unknown=True,
            sponsorship_unknown_allowed_tiers=frozenset({FitTier.A, FitTier.B}),
        ),
        demographics=DemographicPolicy(
            default="prefer_not_to_say",
            race_ethnicity="asian",
            answer_race_ethnicity_when_exact_option_available=True,
            answer_only_when_option_available=True,
        ),
        salary=SalaryPolicy(
            free_text_policy="market_competitive",
            numeric_policy_by_country={"India": Decimal("900000")},
        ),
        legal_attestations={"terms_accurate": True},
    )


def test_asian_demographic_is_used_only_for_an_exact_compatible_option(
    sensitive_policy: SensitiveFieldPolicy,
) -> None:
    resolution = resolve_sensitive_field(
        SensitiveFieldRequest(
            field_id="race",
            kind=SensitiveFieldKind.RACE_ETHNICITY,
            required=True,
            form_options=("Asian", "White", "Prefer not to say"),
        ),
        sensitive_policy,
    )

    assert resolution.action is SensitiveResolutionAction.ANSWER
    assert resolution.answer == "Asian"
    assert resolution.matched_form_option == "Asian"
    assert resolution.safe_to_log_answer is False


def test_demographic_falls_back_to_exact_prefer_not_to_say_option(
    sensitive_policy: SensitiveFieldPolicy,
) -> None:
    resolution = resolve_sensitive_field(
        SensitiveFieldRequest(
            field_id="race",
            kind=SensitiveFieldKind.RACE_ETHNICITY,
            required=True,
            form_options=("South Asian", "Prefer not to say"),
        ),
        sensitive_policy,
    )

    assert resolution.action is SensitiveResolutionAction.ANSWER
    assert resolution.answer == "Prefer not to say"


def test_citizenship_and_work_authorization_are_independent(
    sensitive_policy: SensitiveFieldPolicy,
) -> None:
    citizenship = resolve_sensitive_field(
        SensitiveFieldRequest(
            field_id="citizenship",
            kind=SensitiveFieldKind.CITIZENSHIP,
            required=True,
            country="United States",
        ),
        sensitive_policy,
    )
    authorization = resolve_sensitive_field(
        SensitiveFieldRequest(
            field_id="authorization",
            kind=SensitiveFieldKind.WORK_AUTHORIZATION,
            required=True,
            country="United States",
        ),
        sensitive_policy,
    )
    sponsorship = resolve_sensitive_field(
        SensitiveFieldRequest(
            field_id="sponsorship",
            kind=SensitiveFieldKind.SPONSORSHIP_REQUIRED,
            required=True,
            country="United States",
        ),
        sensitive_policy,
    )

    assert citizenship.answer is False
    assert authorization.answer is False
    assert sponsorship.answer is True


def test_unknown_country_required_authorization_skips_application(
    sensitive_policy: SensitiveFieldPolicy,
) -> None:
    resolution = resolve_sensitive_field(
        SensitiveFieldRequest(
            field_id="authorization",
            kind=SensitiveFieldKind.WORK_AUTHORIZATION,
            required=True,
            country="Singapore",
        ),
        sensitive_policy,
    )

    assert resolution.action is SensitiveResolutionAction.SKIP_APPLICATION
    assert resolution.reason_code is SensitiveReasonCode.COUNTRY_POLICY_MISSING
    assert resolution.answer is None


def test_missing_required_numeric_salary_policy_skips_application(
    sensitive_policy: SensitiveFieldPolicy,
) -> None:
    resolution = resolve_sensitive_field(
        SensitiveFieldRequest(
            field_id="salary",
            kind=SensitiveFieldKind.SALARY_NUMERIC,
            required=True,
            country="Canada",
        ),
        sensitive_policy,
    )

    assert resolution.action is SensitiveResolutionAction.SKIP_APPLICATION
    assert resolution.reason_code is SensitiveReasonCode.NUMERIC_SALARY_POLICY_MISSING


def test_unknown_optional_legal_attestation_is_omitted(
    sensitive_policy: SensitiveFieldPolicy,
) -> None:
    resolution = resolve_sensitive_field(
        SensitiveFieldRequest(
            field_id="optional-attestation",
            kind=SensitiveFieldKind.LEGAL_ATTESTATION,
            required=False,
            attestation_key="unconfigured",
        ),
        sensitive_policy,
    )

    assert resolution.action is SensitiveResolutionAction.OMIT
    assert resolution.reason_code is SensitiveReasonCode.OPTIONAL_FIELD_OMITTED
