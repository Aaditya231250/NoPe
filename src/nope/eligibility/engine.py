from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import cast

from pydantic import JsonValue

from nope.contracts.base import ContractModel, NonNegativeInt, Sha256
from nope.contracts.eligibility import EligibilityDecision, EligibilityReason
from nope.contracts.enums import EligibilityOutcome
from nope.contracts.evidence import EvidenceBoundValue
from nope.contracts.jobs import CanonicalJob
from nope.policy.location import canonical_country, countries_from_locations
from nope.policy.models import EligibilityPolicy
from nope.policy.reasons import EligibilityReasonCode
from nope.policy.roles import canonical_role_family

_EXCLUDED_LEVELS = frozenset({"staff", "principal", "manager", "director"})
_CLOSED_STATUSES = frozenset({"closed", "expired", "filled", "inactive"})
_SPONSORSHIP_YES = frozenset(
    {"yes", "true", "available", "sponsorship available", "offers sponsorship"}
)
_SPONSORSHIP_NO = frozenset({"no", "false", "unavailable", "no sponsorship", "does not sponsor"})
_MANDATORY_CITIZENSHIP_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "canada": (
        re.compile(r"\bcanadian citizen(?:ship)? required\b", re.IGNORECASE),
        re.compile(r"\bmust be (?:a )?canadian citizen\b", re.IGNORECASE),
    ),
    "india": (
        re.compile(r"\bindian citizen(?:ship)? required\b", re.IGNORECASE),
        re.compile(r"\bmust be (?:an )?indian citizen\b", re.IGNORECASE),
    ),
    "united kingdom": (
        re.compile(r"\bbritish citizen(?:ship)? required\b", re.IGNORECASE),
        re.compile(r"\bmust be (?:a )?british citizen\b", re.IGNORECASE),
    ),
    "united states": (
        re.compile(r"\b(?:us|u\.s\.|united states) citizen(?:ship)? required\b", re.IGNORECASE),
        re.compile(r"\bmust be (?:a )?(?:us|u\.s\.|united states) citizen\b", re.IGNORECASE),
    ),
}
_MANDATORY_CLEARANCE_PATTERNS = (
    re.compile(r"\bactive (?:security )?clearance required\b", re.IGNORECASE),
    re.compile(r"\bmust (?:hold|possess) (?:an )?active .*clearance\b", re.IGNORECASE),
)
_CURRENT_AUTHORIZATION_REQUIRED_PATTERNS = (
    re.compile(r"\bmust (?:already )?be (?:legally )?authorized to work\b", re.IGNORECASE),
    re.compile(r"\bmust (?:already )?have (?:the )?right to work\b", re.IGNORECASE),
    re.compile(r"\bexisting work authori[sz]ation (?:is )?required\b", re.IGNORECASE),
    re.compile(r"\bwithout (?:current or future )?(?:visa )?sponsorship\b", re.IGNORECASE),
    re.compile(
        r"\b(?:does not|do not|cannot|unable to) (?:offer|provide)? ?sponsor", re.IGNORECASE
    ),
)
_PERMISSIVE_AUTHORIZATION_PATTERNS = (
    re.compile(r"\b(?:visa )?sponsorship (?:is )?available\b", re.IGNORECASE),
    re.compile(r"\b(?:we|company) (?:can|does|will) sponsor\b", re.IGNORECASE),
    re.compile(r"\bno (?:work )?authori[sz]ation requirement\b", re.IGNORECASE),
)
_LEGAL_TEXT_MARKERS = frozenset(
    {"authorisation", "authorization", "authorized", "citizen", "clearance", "sponsor", "visa"}
)


class EligibilityContext(ContractModel):
    applications_at_company: NonNegativeInt = 0
    duplicate_application: bool = False
    already_submitted: bool = False


class _Disposition(StrEnum):
    HARD = "hard"
    LOW = "low"
    RESEARCH = "research"
    STRETCH = "stretch"
    PASS = "pass"


@dataclass(frozen=True, slots=True)
class _RuleResult:
    disposition: _Disposition
    reason: EligibilityReason


def evaluate_eligibility(
    *,
    job: CanonicalJob,
    context: EligibilityContext,
    policy: EligibilityPolicy,
    policy_sha256: Sha256,
    decided_at: datetime,
) -> EligibilityDecision:
    """Evaluate all hard rules deterministically against evidence thresholds."""

    results: list[_RuleResult] = []
    results.extend(_application_history_rules(job, context, policy))
    results.extend(_status_rules(job, policy))
    results.extend(_role_rules(job, policy))
    results.extend(_experience_rules(job, policy))
    results.extend(_graduation_rules(job, policy))
    results.extend(_location_and_authorization_rules(job, policy))

    dispositions = {result.disposition for result in results}
    if _Disposition.HARD in dispositions:
        outcome = EligibilityOutcome.REJECT_HARD
    elif _Disposition.LOW in dispositions:
        outcome = EligibilityOutcome.REJECT_LOW_VALUE
    elif _Disposition.RESEARCH in dispositions:
        outcome = EligibilityOutcome.RESEARCH_REQUIRED
    elif _Disposition.STRETCH in dispositions:
        outcome = EligibilityOutcome.ELIGIBLE_STRETCH
    else:
        outcome = EligibilityOutcome.ELIGIBLE

    reasons = tuple(result.reason for result in results)
    if not reasons:
        reasons = (
            _reason(
                EligibilityReasonCode.ELIGIBLE,
                "All deterministic eligibility rules passed.",
                observed_value="passed",
                policy_value="eligible",
                evidence_ids=job.source_evidence_ids,
                confidence=job.parser_confidence,
                hard=False,
            ),
        )
    decision_id = _decision_id(job.job_id, outcome, reasons, policy_sha256)
    return EligibilityDecision(
        decision_id=decision_id,
        job_id=job.job_id,
        outcome=outcome,
        reasons=reasons,
        policy_sha256=policy_sha256,
        decided_at=decided_at,
    )


def _application_history_rules(
    job: CanonicalJob,
    context: EligibilityContext,
    policy: EligibilityPolicy,
) -> list[_RuleResult]:
    results: list[_RuleResult] = []
    if context.duplicate_application:
        results.append(
            _result(
                _Disposition.HARD,
                EligibilityReasonCode.DUPLICATE_APPLICATION,
                "The canonical job matches an existing application.",
                True,
                False,
                (),
                1.0,
                hard=True,
            )
        )
    if context.already_submitted:
        results.append(
            _result(
                _Disposition.HARD,
                EligibilityReasonCode.ALREADY_SUBMITTED,
                "The candidate has already submitted to this role.",
                True,
                False,
                (),
                1.0,
                hard=True,
            )
        )
    cap = policy.application.maximum_applications_per_company
    if context.applications_at_company >= cap:
        results.append(
            _result(
                _Disposition.HARD,
                EligibilityReasonCode.COMPANY_CAP_REACHED,
                f"Company application cap reached for {job.company_name}.",
                context.applications_at_company,
                cap,
                (),
                1.0,
                hard=True,
            )
        )
    return results


def _status_rules(job: CanonicalJob, policy: EligibilityPolicy) -> list[_RuleResult]:
    status = job.status.value
    if status is None or _normalize(status) not in _CLOSED_STATUSES:
        return []
    if _can_hard_reject(job.status, policy):
        return [
            _result(
                _Disposition.HARD,
                EligibilityReasonCode.ROLE_CLOSED,
                "The role is explicitly closed.",
                status,
                "open",
                job.status.evidence_ids,
                job.status.confidence,
                hard=True,
            )
        ]
    return [
        _result(
            _Disposition.RESEARCH,
            EligibilityReasonCode.ROLE_STATUS_UNCERTAIN,
            "Closed-role evidence is below the hard-reject threshold.",
            status,
            policy.evidence.hard_reject_minimum,
            job.status.evidence_ids,
            job.status.confidence,
            hard=False,
        )
    ]


def _role_rules(job: CanonicalJob, policy: EligibilityPolicy) -> list[_RuleResult]:
    results: list[_RuleResult] = []
    family = canonical_role_family(job.role_family)
    allowed = {canonical_role_family(value) for value in policy.roles.allowed_families}
    prohibited = {canonical_role_family(value) for value in policy.roles.prohibited_families}
    level_tokens = set(re.findall(r"[a-z]+", _normalize(f"{job.level or ''} {job.title}")))

    excluded_levels = sorted(level_tokens & _EXCLUDED_LEVELS)
    if excluded_levels:
        disposition = (
            _Disposition.HARD if _parser_can_hard_reject(job, policy) else _Disposition.RESEARCH
        )
        results.append(
            _result(
                disposition,
                (
                    EligibilityReasonCode.SENIOR_LEVEL_EXCLUDED
                    if disposition is _Disposition.HARD
                    else EligibilityReasonCode.ROLE_FAMILY_UNCERTAIN
                ),
                "The role has an excluded seniority level."
                if disposition is _Disposition.HARD
                else "Seniority evidence is below the hard-reject threshold.",
                excluded_levels,
                sorted(_EXCLUDED_LEVELS),
                job.source_evidence_ids,
                job.parser_confidence,
                hard=disposition is _Disposition.HARD,
            )
        )
    if family in prohibited:
        disposition = (
            _Disposition.HARD if _parser_can_hard_reject(job, policy) else _Disposition.RESEARCH
        )
        results.append(
            _result(
                disposition,
                (
                    EligibilityReasonCode.ROLE_FAMILY_PROHIBITED
                    if disposition is _Disposition.HARD
                    else EligibilityReasonCode.ROLE_FAMILY_UNCERTAIN
                ),
                "The role family is prohibited by frozen policy."
                if disposition is _Disposition.HARD
                else "Prohibited-family evidence is below the hard-reject threshold.",
                family,
                sorted(prohibited),
                job.source_evidence_ids,
                job.parser_confidence,
                hard=disposition is _Disposition.HARD,
            )
        )
    elif family not in allowed:
        disposition = (
            _Disposition.LOW if _parser_can_hard_reject(job, policy) else _Disposition.RESEARCH
        )
        results.append(
            _result(
                disposition,
                (
                    EligibilityReasonCode.ROLE_FAMILY_NOT_TARGETED
                    if disposition is _Disposition.LOW
                    else EligibilityReasonCode.ROLE_FAMILY_UNCERTAIN
                ),
                "The role family is outside the target set."
                if disposition is _Disposition.LOW
                else "Role-family evidence needs research.",
                family,
                sorted(allowed),
                job.source_evidence_ids,
                job.parser_confidence,
                hard=False,
            )
        )
    elif not job.source_evidence_ids or job.parser_confidence < policy.evidence.research_minimum:
        results.append(
            _result(
                _Disposition.RESEARCH,
                EligibilityReasonCode.ROLE_FAMILY_UNCERTAIN,
                "Target-family evidence is below the research threshold.",
                family,
                policy.evidence.research_minimum,
                job.source_evidence_ids,
                job.parser_confidence,
                hard=False,
            )
        )
    return results


def _experience_rules(job: CanonicalJob, policy: EligibilityPolicy) -> list[_RuleResult]:
    requested = job.requested_experience_years.value
    if requested is None or requested <= policy.roles.maximum_requested_experience_years:
        return []
    if not _can_hard_reject(job.requested_experience_years, policy):
        return [
            _result(
                _Disposition.RESEARCH,
                EligibilityReasonCode.EXPERIENCE_UNCERTAIN,
                "Experience evidence is below the hard-reject threshold.",
                str(requested),
                str(policy.roles.maximum_requested_experience_years),
                job.requested_experience_years.evidence_ids,
                job.requested_experience_years.confidence,
                hard=False,
            )
        ]
    if (
        policy.roles.allow_stretch_roles
        and requested <= policy.roles.tier_a_maximum_requested_experience_years
    ):
        return [
            _result(
                _Disposition.STRETCH,
                EligibilityReasonCode.EXPERIENCE_TIER_A_STRETCH,
                "Experience exceeds the normal ceiling and requires final Tier A ranking.",
                str(requested),
                str(policy.roles.tier_a_maximum_requested_experience_years),
                job.requested_experience_years.evidence_ids,
                job.requested_experience_years.confidence,
                hard=False,
            )
        ]
    return [
        _result(
            _Disposition.HARD,
            EligibilityReasonCode.EXPERIENCE_EXCEEDS_MAXIMUM,
            "Requested experience exceeds the frozen ceiling.",
            str(requested),
            str(policy.roles.tier_a_maximum_requested_experience_years),
            job.requested_experience_years.evidence_ids,
            job.requested_experience_years.confidence,
            hard=True,
        )
    ]


def _graduation_rules(job: CanonicalJob, policy: EligibilityPolicy) -> list[_RuleResult]:
    value = job.graduation_window.value
    if value is None or _graduation_is_nonrestrictive(value):
        return []
    years = {int(year) for year in re.findall(r"\b20\d{2}\b", value)}
    if not years or _graduation_year_is_in_window(policy.candidate_graduation_year, value, years):
        return []
    if _can_hard_reject(job.graduation_window, policy):
        return [
            _result(
                _Disposition.HARD,
                EligibilityReasonCode.GRADUATION_WINDOW_EXCLUDES_CANDIDATE,
                "The explicit graduation window excludes the candidate's graduation year.",
                sorted(years),
                policy.candidate_graduation_year,
                job.graduation_window.evidence_ids,
                job.graduation_window.confidence,
                hard=True,
            )
        ]
    return [
        _result(
            _Disposition.RESEARCH,
            EligibilityReasonCode.GRADUATION_WINDOW_UNCERTAIN,
            "Graduation-window evidence is below the hard-reject threshold.",
            sorted(years),
            policy.candidate_graduation_year,
            job.graduation_window.evidence_ids,
            job.graduation_window.confidence,
            hard=False,
        )
    ]


def _location_and_authorization_rules(
    job: CanonicalJob,
    policy: EligibilityPolicy,
) -> list[_RuleResult]:
    policy_countries = (
        set(policy.location.allowed_countries)
        | set(policy.location.prohibited_countries)
        | set(policy.authorization.current_work_authorization_by_country)
        | set(policy.authorization.requires_sponsorship_by_country)
    )
    countries = countries_from_locations(job.locations, policy_countries=policy_countries)
    if not job.source_evidence_ids or job.parser_confidence < policy.evidence.research_minimum:
        return [
            _result(
                _Disposition.RESEARCH,
                EligibilityReasonCode.LOCATION_UNRESOLVED,
                "Location evidence is below the research threshold.",
                list(job.locations),
                policy.evidence.research_minimum,
                job.source_evidence_ids,
                job.parser_confidence,
                hard=False,
            )
        ]
    if not countries:
        return [
            _result(
                _Disposition.RESEARCH,
                EligibilityReasonCode.LOCATION_UNRESOLVED,
                "No country can be resolved without inferring from a city or remote label.",
                list(job.locations),
                sorted(policy_countries),
                job.source_evidence_ids,
                job.parser_confidence,
                hard=False,
            )
        ]

    allowed = {canonical_country(country) for country in policy.location.allowed_countries}
    prohibited = {canonical_country(country) for country in policy.location.prohibited_countries}
    viable: list[_RuleResult] = []
    blocked: list[_RuleResult] = []
    uncertain: list[_RuleResult] = []
    low_value: list[_RuleResult] = []
    for country in countries:
        if country in prohibited:
            hard = job.parser_confidence >= policy.evidence.hard_reject_minimum
            blocked.append(
                _result(
                    _Disposition.HARD if hard else _Disposition.RESEARCH,
                    (
                        EligibilityReasonCode.PROHIBITED_LOCATION
                        if hard
                        else EligibilityReasonCode.LOCATION_UNRESOLVED
                    ),
                    "The job is only available in a prohibited country."
                    if hard
                    else "Prohibited-location evidence is below the hard-reject threshold.",
                    country,
                    sorted(prohibited),
                    job.source_evidence_ids,
                    job.parser_confidence,
                    hard=hard,
                )
            )
            continue
        if country not in allowed:
            certain = job.parser_confidence >= policy.evidence.hard_reject_minimum
            low_value.append(
                _result(
                    _Disposition.LOW if certain else _Disposition.RESEARCH,
                    (
                        EligibilityReasonCode.LOCATION_NOT_TARGETED
                        if certain
                        else EligibilityReasonCode.LOCATION_UNRESOLVED
                    ),
                    "The location is outside the frozen target-country set."
                    if certain
                    else "Non-target location evidence needs research.",
                    country,
                    sorted(allowed),
                    job.source_evidence_ids,
                    job.parser_confidence,
                    hard=False,
                )
            )
            continue
        result = _country_authorization_result(country, job, policy)
        if result.disposition is _Disposition.PASS:
            viable.append(result)
        elif result.disposition is _Disposition.RESEARCH:
            uncertain.append(result)
        else:
            blocked.append(result)

    # A multi-location job remains viable when any explicit location is safe.
    if viable:
        return [*_work_arrangement_rules(job, countries, policy), viable[0]]
    if uncertain:
        return uncertain
    if low_value:
        return low_value
    return blocked


def _country_authorization_result(
    country: str,
    job: CanonicalJob,
    policy: EligibilityPolicy,
) -> _RuleResult:
    authorization_text = job.authorization_text.value or ""
    if _has_mandatory_unavailable_clearance(authorization_text, policy):
        if _can_hard_reject(job.authorization_text, policy):
            return _result(
                _Disposition.HARD,
                EligibilityReasonCode.CITIZENSHIP_OR_CLEARANCE_UNAVAILABLE,
                "The role has a mandatory citizenship or clearance condition not in policy.",
                authorization_text,
                sorted(policy.authorization.citizenships),
                job.authorization_text.evidence_ids,
                job.authorization_text.confidence,
                hard=True,
            )
        return _result(
            _Disposition.RESEARCH,
            EligibilityReasonCode.AUTHORIZATION_POLICY_MISSING,
            "Citizenship or clearance evidence is below the hard-reject threshold.",
            authorization_text,
            policy.evidence.hard_reject_minimum,
            job.authorization_text.evidence_ids,
            job.authorization_text.confidence,
            hard=False,
        )

    authorized = _country_lookup(
        policy.authorization.current_work_authorization_by_country, country
    )
    sponsorship_required = _country_lookup(
        policy.authorization.requires_sponsorship_by_country, country
    )
    if authorized is None or sponsorship_required is None:
        return _result(
            _Disposition.RESEARCH,
            EligibilityReasonCode.AUTHORIZATION_POLICY_MISSING,
            "Country-level authorization facts are incomplete; citizenship is not substituted.",
            country,
            "explicit authorization and sponsorship values",
            (),
            1.0,
            hard=False,
        )
    if not authorized and _requires_current_authorization(authorization_text):
        if _can_hard_reject(job.authorization_text, policy):
            return _result(
                _Disposition.HARD,
                EligibilityReasonCode.AUTHORIZATION_REQUIREMENT_UNMET,
                f"Current authorization in {country} is required and explicitly absent.",
                authorization_text,
                True,
                job.authorization_text.evidence_ids,
                job.authorization_text.confidence,
                hard=True,
            )
        return _result(
            _Disposition.RESEARCH,
            EligibilityReasonCode.AUTHORIZATION_TEXT_UNRESOLVED,
            "A possible current-authorization requirement is below the hard-reject threshold.",
            authorization_text,
            policy.evidence.hard_reject_minimum,
            job.authorization_text.evidence_ids,
            job.authorization_text.confidence,
            hard=False,
        )
    if _authorization_text_is_unresolved(authorization_text):
        return _result(
            _Disposition.RESEARCH,
            EligibilityReasonCode.AUTHORIZATION_TEXT_UNRESOLVED,
            "Legal authorization text is not recognized by deterministic policy rules.",
            authorization_text,
            "recognized legal wording or human review",
            job.authorization_text.evidence_ids,
            job.authorization_text.confidence,
            hard=False,
        )
    if authorized:
        return _result(
            _Disposition.PASS,
            EligibilityReasonCode.AUTHORIZATION_CONFIRMED,
            f"Current work authorization is explicitly confirmed for {country}.",
            True,
            True,
            job.source_evidence_ids,
            1.0,
            hard=False,
        )
    if not sponsorship_required:
        return _result(
            _Disposition.RESEARCH,
            EligibilityReasonCode.AUTHORIZATION_CONFLICT,
            "Authorization is false while sponsorship need is also false; policy conflicts.",
            {"authorized": False, "sponsorship_required": False},
            "consistent explicit legal facts",
            (),
            1.0,
            hard=False,
        )

    sponsorship = _sponsorship_state(job.sponsorship.value)
    if sponsorship is True and _can_hard_reject(job.sponsorship, policy):
        return _result(
            _Disposition.PASS,
            EligibilityReasonCode.SPONSORSHIP_CONFIRMED,
            f"Sponsorship is explicitly available for a candidate needing it in {country}.",
            job.sponsorship.value or "",
            True,
            job.sponsorship.evidence_ids,
            job.sponsorship.confidence,
            hard=False,
        )
    if sponsorship is False and _can_hard_reject(job.sponsorship, policy):
        return _result(
            _Disposition.HARD,
            EligibilityReasonCode.SPONSORSHIP_UNAVAILABLE,
            f"The candidate needs sponsorship in {country}, but the role will not sponsor.",
            job.sponsorship.value or "",
            True,
            job.sponsorship.evidence_ids,
            job.sponsorship.confidence,
            hard=True,
        )
    return _result(
        _Disposition.RESEARCH,
        EligibilityReasonCode.SPONSORSHIP_UNKNOWN,
        f"Sponsorship for {country} is unknown or below the decision threshold.",
        job.sponsorship.value or "unknown",
        {
            "allow_unknown": policy.authorization.allow_apply_when_sponsorship_unknown,
            "allowed_tiers": sorted(
                tier.value for tier in policy.authorization.sponsorship_unknown_allowed_tiers
            ),
        },
        job.sponsorship.evidence_ids,
        job.sponsorship.confidence,
        hard=False,
    )


def _work_arrangement_rules(
    job: CanonicalJob,
    countries: tuple[str, ...],
    policy: EligibilityPolicy,
) -> list[_RuleResult]:
    value = job.remote_policy.value
    if value is None:
        return []
    arrangement = canonical_role_family(value)
    allowed = True
    if arrangement in {"on_site", "onsite"}:
        allowed = policy.location.on_site_allowed
    elif arrangement == "hybrid":
        allowed = policy.location.hybrid_allowed
    elif arrangement in {"remote", "remote_only"} and "india" in countries:
        allowed = policy.location.remote_from_india_allowed

    evidence_sufficient = bool(job.remote_policy.evidence_ids) and (
        job.remote_policy.confidence >= policy.evidence.research_minimum
    )
    if not allowed:
        disposition = _Disposition.LOW if evidence_sufficient else _Disposition.RESEARCH
        return [
            _result(
                disposition,
                (
                    EligibilityReasonCode.WORK_ARRANGEMENT_NOT_ALLOWED
                    if disposition is _Disposition.LOW
                    else EligibilityReasonCode.LOCATION_UNRESOLVED
                ),
                "The work arrangement is disabled by frozen location policy."
                if disposition is _Disposition.LOW
                else "Work-arrangement evidence needs research.",
                value,
                {
                    "remote_from_india": policy.location.remote_from_india_allowed,
                    "on_site": policy.location.on_site_allowed,
                    "hybrid": policy.location.hybrid_allowed,
                },
                job.remote_policy.evidence_ids,
                job.remote_policy.confidence,
                hard=False,
            )
        ]

    requires_relocation = (
        arrangement in {"on_site", "onsite", "hybrid"}
        and bool(countries)
        and "india" not in countries
    )
    if requires_relocation and not policy.location.willing_to_relocate:
        return [
            _result(
                _Disposition.LOW if evidence_sufficient else _Disposition.RESEARCH,
                (
                    EligibilityReasonCode.RELOCATION_NOT_ALLOWED
                    if evidence_sufficient
                    else EligibilityReasonCode.LOCATION_UNRESOLVED
                ),
                "The role requires relocation that frozen policy does not allow."
                if evidence_sufficient
                else "Relocation evidence needs research.",
                list(countries),
                policy.location.willing_to_relocate,
                job.remote_policy.evidence_ids,
                job.remote_policy.confidence,
                hard=False,
            )
        ]
    return []


def _result(
    disposition: _Disposition,
    code: EligibilityReasonCode,
    message: str,
    observed_value: object,
    policy_value: object,
    evidence_ids: tuple[str, ...],
    confidence: float,
    *,
    hard: bool,
) -> _RuleResult:
    return _RuleResult(
        disposition=disposition,
        reason=_reason(
            code,
            message,
            observed_value=observed_value,
            policy_value=policy_value,
            evidence_ids=evidence_ids,
            confidence=confidence,
            hard=hard,
        ),
    )


def _reason(
    code: EligibilityReasonCode,
    message: str,
    *,
    observed_value: object,
    policy_value: object,
    evidence_ids: tuple[str, ...],
    confidence: float,
    hard: bool,
) -> EligibilityReason:
    return EligibilityReason(
        rule_id=code.value,
        message=message,
        observed_value=_json_value(observed_value),
        policy_value=_json_value(policy_value),
        evidence_ids=evidence_ids,
        confidence=confidence,
        hard=hard,
    )


def _decision_id(
    job_id: str,
    outcome: EligibilityOutcome,
    reasons: tuple[EligibilityReason, ...],
    policy_sha256: str,
) -> str:
    payload = {
        "job_id": job_id,
        "outcome": outcome.value,
        "policy_sha256": policy_sha256,
        "reasons": [reason.model_dump(mode="json") for reason in reasons],
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def _can_hard_reject[T](value: EvidenceBoundValue[T], policy: EligibilityPolicy) -> bool:
    return bool(value.evidence_ids) and value.confidence >= policy.evidence.hard_reject_minimum


def _sponsorship_state(value: str | None) -> bool | None:
    if value is None:
        return None
    normalized = _normalize(value)
    if normalized in _SPONSORSHIP_YES:
        return True
    if normalized in _SPONSORSHIP_NO:
        return False
    return None


def _has_mandatory_unavailable_clearance(text: str, policy: EligibilityPolicy) -> bool:
    citizenships = {canonical_country(country) for country in policy.authorization.citizenships}
    for country, patterns in _MANDATORY_CITIZENSHIP_PATTERNS.items():
        if any(pattern.search(text) for pattern in patterns):
            return country not in citizenships
    return any(pattern.search(text) for pattern in _MANDATORY_CLEARANCE_PATTERNS)


def _requires_current_authorization(text: str) -> bool:
    return any(pattern.search(text) for pattern in _CURRENT_AUTHORIZATION_REQUIRED_PATTERNS)


def _authorization_text_is_unresolved(text: str) -> bool:
    if not text.strip():
        return False
    if _requires_current_authorization(text):
        return False
    if any(pattern.search(text) for pattern in _PERMISSIVE_AUTHORIZATION_PATTERNS):
        return False
    tokens = set(re.findall(r"[a-z]+", text.casefold()))
    return bool(tokens & _LEGAL_TEXT_MARKERS)


def _graduation_is_nonrestrictive(value: str) -> bool:
    normalized = _normalize(value)
    return normalized in {"not specified", "none", "no graduation requirement", "any"}


def _graduation_year_is_in_window(candidate_year: int, text: str, years: set[int]) -> bool:
    if candidate_year in years:
        return True
    ranges = re.findall(
        r"\b(20\d{2})\s*(?:-|\N{EN DASH}|to|through)\s*(20\d{2})\b",
        text,
    )
    return any(int(start) <= candidate_year <= int(end) for start, end in ranges)


def _parser_can_hard_reject(job: CanonicalJob, policy: EligibilityPolicy) -> bool:
    return bool(job.source_evidence_ids) and (
        job.parser_confidence >= policy.evidence.hard_reject_minimum
    )


def _country_lookup[T](mapping: dict[str, T], country: str) -> T | None:
    wanted = canonical_country(country)
    for configured, value in mapping.items():
        if canonical_country(configured) == wanted:
            return value
    return None


def _json_value(value: object) -> JsonValue:
    # Round-trip through JSON to guarantee the frozen contract receives only
    # JSON-compatible types and to keep reason payloads deterministic.
    return cast(JsonValue, json.loads(json.dumps(value, sort_keys=True, default=str)))


def _normalize(value: str) -> str:
    return " ".join(value.casefold().replace("-", "_").split())
