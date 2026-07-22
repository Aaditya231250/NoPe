from __future__ import annotations

from decimal import Decimal

from pydantic import Field, model_validator

from nope.contracts.base import Confidence, ContractModel, NonNegativeInt, PositiveInt, Score
from nope.contracts.enums import FitTier
from nope.policy.location import canonical_country
from nope.policy.roles import canonical_role_family


class EvidenceThresholdPolicy(ContractModel):
    """Confidence requirements for policy facts.

    Values below ``hard_reject_minimum`` can request research, but cannot produce
    a hard rejection.
    """

    research_minimum: Confidence = 0.50
    hard_reject_minimum: Confidence = 0.90

    @model_validator(mode="after")
    def thresholds_are_ordered(self) -> EvidenceThresholdPolicy:
        if self.research_minimum > self.hard_reject_minimum:
            raise ValueError("research confidence cannot exceed hard-reject confidence")
        return self


class AuthorizationPolicy(ContractModel):
    citizenships: frozenset[str]
    current_work_authorization_by_country: dict[str, bool]
    requires_sponsorship_by_country: dict[str, bool]
    allow_apply_when_sponsorship_unknown: bool = False
    sponsorship_unknown_allowed_tiers: frozenset[FitTier] = frozenset()

    @model_validator(mode="after")
    def unknown_sponsorship_policy_is_coherent(self) -> AuthorizationPolicy:
        if not self.allow_apply_when_sponsorship_unknown and self.sponsorship_unknown_allowed_tiers:
            raise ValueError("unknown sponsorship tiers require the policy to allow unknowns")
        if FitTier.REJECT in self.sponsorship_unknown_allowed_tiers:
            raise ValueError("reject is not an admissible sponsorship-unknown tier")
        _validate_country_map(self.current_work_authorization_by_country, "authorization")
        _validate_country_map(self.requires_sponsorship_by_country, "sponsorship")
        return self


class LocationPolicy(ContractModel):
    willing_to_relocate: bool
    allowed_countries: frozenset[str]
    prohibited_countries: frozenset[str] = frozenset()
    remote_from_india_allowed: bool
    on_site_allowed: bool
    hybrid_allowed: bool

    @model_validator(mode="after")
    def countries_do_not_conflict(self) -> LocationPolicy:
        overlap = {canonical_country(value) for value in self.allowed_countries} & {
            canonical_country(value) for value in self.prohibited_countries
        }
        if overlap:
            raise ValueError(f"countries cannot be both allowed and prohibited: {sorted(overlap)}")
        return self


class RolePolicy(ContractModel):
    allowed_families: frozenset[str]
    prohibited_families: frozenset[str]
    maximum_requested_experience_years: Decimal = Field(ge=0)
    tier_a_maximum_requested_experience_years: Decimal = Field(ge=0)
    allow_stretch_roles: bool

    @model_validator(mode="after")
    def role_rules_are_coherent(self) -> RolePolicy:
        overlap = {canonical_role_family(value) for value in self.allowed_families} & {
            canonical_role_family(value) for value in self.prohibited_families
        }
        if overlap:
            raise ValueError(f"role families cannot be both allowed and prohibited: {overlap}")
        if self.tier_a_maximum_requested_experience_years < (
            self.maximum_requested_experience_years
        ):
            raise ValueError("Tier A experience ceiling cannot be below the normal ceiling")
        if not self.allow_stretch_roles and (
            self.tier_a_maximum_requested_experience_years
            != self.maximum_requested_experience_years
        ):
            raise ValueError("disabled stretch roles must use the normal experience ceiling")
        return self


class ApplicationPolicy(ContractModel):
    minimum_fit_score: Score
    maximum_applications_per_company: PositiveInt
    skip_if_unknown_required_question: bool = True
    skip_if_salary_requires_number_and_policy_missing: bool = True
    skip_if_legal_attestation_unknown: bool = True


class EligibilityPolicy(ContractModel):
    evidence: EvidenceThresholdPolicy
    authorization: AuthorizationPolicy
    location: LocationPolicy
    roles: RolePolicy
    application: ApplicationPolicy
    candidate_graduation_year: int = Field(ge=2000, le=2200)

    @model_validator(mode="after")
    def authorization_exists_for_target_countries(self) -> EligibilityPolicy:
        authorization_keys = {
            canonical_country(country)
            for country in self.authorization.current_work_authorization_by_country
        }
        sponsorship_keys = {
            canonical_country(country)
            for country in self.authorization.requires_sponsorship_by_country
        }
        overlapping = authorization_keys & sponsorship_keys
        if not overlapping:
            raise ValueError(
                "at least one country needs explicit authorization and sponsorship facts"
            )
        return self


class FitTierPolicy(ContractModel):
    """Frozen deterministic boundaries; a model never supplies the resulting tier."""

    tier_a_minimum: Score = 0.88
    tier_b_minimum: Score = 0.80
    tier_c_minimum: Score = 0.72

    @model_validator(mode="after")
    def thresholds_descend(self) -> FitTierPolicy:
        if not self.tier_a_minimum > self.tier_b_minimum > self.tier_c_minimum:
            raise ValueError("fit thresholds must satisfy A > B > C")
        return self


class DemographicPolicy(ContractModel):
    default: str = "prefer_not_to_say"
    race_ethnicity: str | None = None
    answer_race_ethnicity_when_exact_option_available: bool = False
    answer_only_when_option_available: bool = True


class SalaryPolicy(ContractModel):
    free_text_policy: str | None = None
    numeric_policy_by_country: dict[str, Decimal] = Field(default_factory=dict)


class SensitiveFieldPolicy(ContractModel):
    authorization: AuthorizationPolicy
    demographics: DemographicPolicy
    salary: SalaryPolicy
    legal_attestations: dict[str, bool | str] = Field(default_factory=dict)


class RateLimitPolicy(ContractModel):
    target_submissions_per_hour: PositiveInt
    max_submissions_per_hour: PositiveInt
    max_submissions_per_day: PositiveInt
    min_seconds_between_submissions: PositiveInt
    maximum_applications_per_company: PositiveInt
    per_company_max_concurrency: PositiveInt = 1

    @model_validator(mode="after")
    def target_does_not_exceed_cap(self) -> RateLimitPolicy:
        if self.target_submissions_per_hour > self.max_submissions_per_hour:
            raise ValueError("target submissions cannot exceed the hourly hard cap")
        if self.per_company_max_concurrency != 1:
            raise ValueError("V1 requires per-company submission serialization")
        return self


class TierBudgetPolicy(ContractModel):
    max_ai_cost_per_application_usd: Decimal = Field(ge=0)
    deep_company_research: bool
    max_answer_rewrites: NonNegativeInt


class PaidBudgetPolicy(ContractModel):
    total_budget_usd: Decimal = Field(gt=0)
    warning_usd: Decimal = Field(ge=0)
    disable_deep_research_usd: Decimal = Field(ge=0)
    hard_stop_usd: Decimal = Field(gt=0)
    stage_budgets_usd: dict[str, Decimal]
    tier_budgets: dict[FitTier, TierBudgetPolicy]

    @model_validator(mode="after")
    def budgets_are_coherent(self) -> PaidBudgetPolicy:
        if not (
            self.warning_usd
            <= self.disable_deep_research_usd
            <= self.hard_stop_usd
            <= self.total_budget_usd
        ):
            raise ValueError(
                "budget thresholds must be ordered warning <= disable <= hard <= total"
            )
        if not self.stage_budgets_usd:
            raise ValueError("at least one stage budget is required")
        if any(amount < 0 for amount in self.stage_budgets_usd.values()):
            raise ValueError("stage budgets cannot be negative")
        if sum(self.stage_budgets_usd.values(), start=Decimal("0")) > self.total_budget_usd:
            raise ValueError("stage budgets cannot exceed the total budget")
        expected_tiers = {FitTier.A, FitTier.B, FitTier.C}
        if set(self.tier_budgets) != expected_tiers:
            raise ValueError("tier budgets must define exactly A, B, and C")
        return self


def _validate_country_map(values: dict[str, bool], label: str) -> None:
    normalized: dict[str, bool] = {}
    for country, value in values.items():
        key = canonical_country(country)
        if key in normalized and normalized[key] is not value:
            raise ValueError(f"conflicting {label} values for {key}")
        normalized[key] = value
