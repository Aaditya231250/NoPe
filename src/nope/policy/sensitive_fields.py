from __future__ import annotations

from decimal import Decimal
from enum import StrEnum

from nope.contracts.base import ContractModel, JsonPayload
from nope.policy.location import canonical_country
from nope.policy.models import SensitiveFieldPolicy
from nope.policy.reasons import SensitiveReasonCode


class SensitiveFieldKind(StrEnum):
    RACE_ETHNICITY = "race_ethnicity"
    CITIZENSHIP = "citizenship"
    WORK_AUTHORIZATION = "work_authorization"
    SPONSORSHIP_REQUIRED = "sponsorship_required"
    SALARY_FREE_TEXT = "salary_free_text"
    SALARY_NUMERIC = "salary_numeric"
    LEGAL_ATTESTATION = "legal_attestation"


class SensitiveResolutionAction(StrEnum):
    ANSWER = "answer"
    OMIT = "omit"
    SKIP_APPLICATION = "skip_application"


class SensitiveFieldRequest(ContractModel):
    field_id: str
    kind: SensitiveFieldKind
    required: bool
    country: str | None = None
    form_options: tuple[str, ...] = ()
    attestation_key: str | None = None


class SensitiveResolution(ContractModel):
    action: SensitiveResolutionAction
    reason_code: SensitiveReasonCode
    answer: JsonPayload | None
    policy_path: str | None
    safe_to_log_answer: bool = False
    matched_form_option: str | None = None


def resolve_sensitive_field(
    request: SensitiveFieldRequest,
    policy: SensitiveFieldPolicy,
) -> SensitiveResolution:
    """Resolve a sensitive field from frozen policy only—never from model output."""

    if request.kind is SensitiveFieldKind.RACE_ETHNICITY:
        return _resolve_race(request, policy)
    if request.kind is SensitiveFieldKind.CITIZENSHIP:
        return _resolve_country_boolean(
            request,
            configured_countries=policy.authorization.citizenships,
            path="authorization.citizenships",
        )
    if request.kind is SensitiveFieldKind.WORK_AUTHORIZATION:
        return _resolve_country_map(
            request,
            values=policy.authorization.current_work_authorization_by_country,
            path="authorization.current_work_authorization_by_country",
        )
    if request.kind is SensitiveFieldKind.SPONSORSHIP_REQUIRED:
        return _resolve_country_map(
            request,
            values=policy.authorization.requires_sponsorship_by_country,
            path="authorization.requires_sponsorship_by_country",
        )
    if request.kind is SensitiveFieldKind.SALARY_FREE_TEXT:
        return _answer_or_missing(
            request,
            policy.salary.free_text_policy,
            "salary.free_text_policy",
        )
    if request.kind is SensitiveFieldKind.SALARY_NUMERIC:
        if request.country is None:
            return _missing(request, SensitiveReasonCode.COUNTRY_MISSING)
        amount = _country_lookup(policy.salary.numeric_policy_by_country, request.country)
        if amount is None:
            return _missing(request, SensitiveReasonCode.NUMERIC_SALARY_POLICY_MISSING)
        return _answered(amount, "salary.numeric_policy_by_country")
    if request.kind is SensitiveFieldKind.LEGAL_ATTESTATION:
        if request.attestation_key is None:
            return _missing(request, SensitiveReasonCode.REQUIRED_POLICY_VALUE_MISSING)
        answer = policy.legal_attestations.get(request.attestation_key)
        return _answer_or_missing(
            request,
            answer,
            f"legal_attestations.{request.attestation_key}",
        )
    return _missing(request, SensitiveReasonCode.UNSUPPORTED_SENSITIVE_FIELD)


def _resolve_race(
    request: SensitiveFieldRequest,
    policy: SensitiveFieldPolicy,
) -> SensitiveResolution:
    demographics = policy.demographics
    race = demographics.race_ethnicity
    if demographics.answer_race_ethnicity_when_exact_option_available and race is not None:
        matched = _find_exact_option(request.form_options, race)
        if matched is not None:
            return _answered(
                matched,
                "demographics.race_ethnicity",
                matched_form_option=matched,
            )

    default_match = _find_default_option(request.form_options, demographics.default)
    if default_match is not None:
        return _answered(
            default_match,
            "demographics.default",
            matched_form_option=default_match,
        )
    if demographics.answer_only_when_option_available or request.form_options:
        return _missing(request, SensitiveReasonCode.EXACT_OPTION_UNAVAILABLE)
    return _answer_or_missing(request, demographics.default, "demographics.default")


def _resolve_country_boolean(
    request: SensitiveFieldRequest,
    *,
    configured_countries: frozenset[str],
    path: str,
) -> SensitiveResolution:
    if request.country is None:
        return _missing(request, SensitiveReasonCode.COUNTRY_MISSING)
    wanted = canonical_country(request.country)
    known = {canonical_country(country) for country in configured_countries}
    return _answered(wanted in known, path)


def _resolve_country_map(
    request: SensitiveFieldRequest,
    *,
    values: dict[str, bool],
    path: str,
) -> SensitiveResolution:
    if request.country is None:
        return _missing(request, SensitiveReasonCode.COUNTRY_MISSING)
    answer = _country_lookup(values, request.country)
    if answer is None:
        return _missing(request, SensitiveReasonCode.COUNTRY_POLICY_MISSING)
    return _answered(answer, path)


def _country_lookup[T](values: dict[str, T], country: str) -> T | None:
    wanted = canonical_country(country)
    for configured_country, value in values.items():
        if canonical_country(configured_country) == wanted:
            return value
    return None


def _find_exact_option(options: tuple[str, ...], desired: str) -> str | None:
    desired_key = _option_key(desired)
    return next((option for option in options if _option_key(option) == desired_key), None)


def _find_default_option(options: tuple[str, ...], default: str) -> str | None:
    default_key = _option_key(default)
    compatible = {default_key}
    if default_key == "prefer not to say":
        compatible.update(
            {
                "decline to answer",
                "decline to self identify",
                "prefer not to answer",
            }
        )
    return next((option for option in options if _option_key(option) in compatible), None)


def _option_key(value: str) -> str:
    return " ".join(value.casefold().replace("_", " ").replace("-", " ").split())


def _answer_or_missing(
    request: SensitiveFieldRequest,
    value: bool | str | Decimal | None,
    path: str,
) -> SensitiveResolution:
    if value is None or (isinstance(value, str) and not value.strip()):
        return _missing(request, SensitiveReasonCode.REQUIRED_POLICY_VALUE_MISSING)
    return _answered(value, path)


def _answered(
    answer: bool | str | Decimal,
    path: str,
    *,
    matched_form_option: str | None = None,
) -> SensitiveResolution:
    serializable_answer: bool | str
    if isinstance(answer, Decimal):
        serializable_answer = str(answer)
    else:
        serializable_answer = answer
    return SensitiveResolution(
        action=SensitiveResolutionAction.ANSWER,
        reason_code=SensitiveReasonCode.ANSWER_FROM_FROZEN_POLICY,
        answer=serializable_answer,
        policy_path=path,
        safe_to_log_answer=False,
        matched_form_option=matched_form_option,
    )


def _missing(
    request: SensitiveFieldRequest,
    reason: SensitiveReasonCode,
) -> SensitiveResolution:
    action = (
        SensitiveResolutionAction.SKIP_APPLICATION
        if request.required
        else SensitiveResolutionAction.OMIT
    )
    if action is SensitiveResolutionAction.OMIT:
        reason = SensitiveReasonCode.OPTIONAL_FIELD_OMITTED
    return SensitiveResolution(
        action=action,
        reason_code=reason,
        answer=None,
        policy_path=None,
        safe_to_log_answer=False,
        matched_form_option=None,
    )
