from __future__ import annotations

from enum import StrEnum


class EligibilityReasonCode(StrEnum):
    """Stable, reportable reason codes emitted by deterministic eligibility rules."""

    DUPLICATE_APPLICATION = "eligibility.duplicate_application"
    ALREADY_SUBMITTED = "eligibility.already_submitted"
    COMPANY_CAP_REACHED = "eligibility.company_cap_reached"
    ROLE_CLOSED = "eligibility.role_closed"
    ROLE_STATUS_UNCERTAIN = "eligibility.role_status_uncertain"
    SENIOR_LEVEL_EXCLUDED = "eligibility.senior_level_excluded"
    ROLE_FAMILY_PROHIBITED = "eligibility.role_family_prohibited"
    ROLE_FAMILY_NOT_TARGETED = "eligibility.role_family_not_targeted"
    ROLE_FAMILY_UNCERTAIN = "eligibility.role_family_uncertain"
    EXPERIENCE_EXCEEDS_MAXIMUM = "eligibility.experience_exceeds_maximum"
    EXPERIENCE_TIER_A_STRETCH = "eligibility.experience_tier_a_stretch"
    EXPERIENCE_UNCERTAIN = "eligibility.experience_uncertain"
    GRADUATION_WINDOW_EXCLUDES_CANDIDATE = "eligibility.graduation_window_excludes_candidate"
    GRADUATION_WINDOW_UNCERTAIN = "eligibility.graduation_window_uncertain"
    PROHIBITED_LOCATION = "eligibility.prohibited_location"
    LOCATION_NOT_TARGETED = "eligibility.location_not_targeted"
    LOCATION_UNRESOLVED = "eligibility.location_unresolved"
    WORK_ARRANGEMENT_NOT_ALLOWED = "eligibility.work_arrangement_not_allowed"
    RELOCATION_NOT_ALLOWED = "eligibility.relocation_not_allowed"
    AUTHORIZATION_CONFIRMED = "eligibility.authorization_confirmed"
    AUTHORIZATION_POLICY_MISSING = "eligibility.authorization_policy_missing"
    AUTHORIZATION_REQUIREMENT_UNMET = "eligibility.authorization_requirement_unmet"
    AUTHORIZATION_TEXT_UNRESOLVED = "eligibility.authorization_text_unresolved"
    AUTHORIZATION_CONFLICT = "eligibility.authorization_conflict"
    SPONSORSHIP_CONFIRMED = "eligibility.sponsorship_confirmed"
    SPONSORSHIP_UNAVAILABLE = "eligibility.sponsorship_unavailable"
    SPONSORSHIP_UNKNOWN = "eligibility.sponsorship_unknown"
    SPONSORSHIP_UNKNOWN_ALLOWED_BY_TIER = "eligibility.sponsorship_unknown_allowed_by_tier"
    SPONSORSHIP_UNKNOWN_TIER_TOO_LOW = "eligibility.sponsorship_unknown_tier_too_low"
    CITIZENSHIP_OR_CLEARANCE_UNAVAILABLE = "eligibility.citizenship_or_clearance_unavailable"
    ELIGIBLE = "eligibility.eligible"


class FitReasonCode(StrEnum):
    BELOW_MINIMUM_SCORE = "fit.below_minimum_score"
    TIER_A = "fit.tier_a"
    TIER_B = "fit.tier_b"
    TIER_C = "fit.tier_c"
    STRETCH_REQUIRES_TIER_A = "fit.stretch_requires_tier_a"
    INELIGIBLE = "fit.ineligible"


class SensitiveReasonCode(StrEnum):
    ANSWER_FROM_FROZEN_POLICY = "sensitive.answer_from_frozen_policy"
    OPTIONAL_FIELD_OMITTED = "sensitive.optional_field_omitted"
    REQUIRED_POLICY_VALUE_MISSING = "sensitive.required_policy_value_missing"
    COUNTRY_MISSING = "sensitive.country_missing"
    COUNTRY_POLICY_MISSING = "sensitive.country_policy_missing"
    EXACT_OPTION_UNAVAILABLE = "sensitive.exact_option_unavailable"
    NUMERIC_SALARY_POLICY_MISSING = "sensitive.numeric_salary_policy_missing"
    UNSUPPORTED_SENSITIVE_FIELD = "sensitive.unsupported_field"


class RateReasonCode(StrEnum):
    ALLOWED = "rate.allowed"
    COMPANY_CAP_REACHED = "rate.company_cap_reached"
    COMPANY_ALREADY_ACTIVE = "rate.company_already_active"
    HOURLY_LIMIT_REACHED = "rate.hourly_limit_reached"
    DAILY_LIMIT_REACHED = "rate.daily_limit_reached"
    MINIMUM_INTERVAL_NOT_ELAPSED = "rate.minimum_interval_not_elapsed"


class BudgetReasonCode(StrEnum):
    ALLOWED = "budget.allowed"
    GLOBAL_HARD_STOP = "budget.global_hard_stop"
    STAGE_NOT_CONFIGURED = "budget.stage_not_configured"
    STAGE_BUDGET_EXCEEDED = "budget.stage_budget_exceeded"
    TIER_NOT_CONFIGURED = "budget.tier_not_configured"
    TIER_APPLICATION_BUDGET_EXCEEDED = "budget.tier_application_budget_exceeded"
