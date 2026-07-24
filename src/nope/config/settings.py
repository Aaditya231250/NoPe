from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from nope.config.capabilities import resolve_runtime_capabilities
from nope.config.defaults import (
    DEFAULT_APP_MODE,
    DEFAULT_EXTERNAL_NETWORK_ENABLED,
    DEFAULT_MODEL_PROVIDER,
    DEFAULT_SUBMISSION_ENABLED,
    DEFAULT_WEB_PROVIDER,
    ResolvedSafetySettings,
)
from nope.contracts.releases import RunRelease
from nope.contracts.runtime import RuntimeCapabilities


class SettingsModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, validate_default=True)


class CandidateSettings(SettingsModel):
    legal_name: str = ""
    preferred_name: str = ""
    email: str = ""
    phone: str = ""
    current_company: str = ""
    current_city: str = ""
    current_country: str = ""
    graduation_date: str = ""
    availability_date: str = ""
    linkedin_url: str = ""
    github_url: str = ""
    portfolio_url: str = ""
    grade_point_average: Decimal | None = Field(default=None, ge=0)
    grade_point_scale: Decimal | None = Field(default=None, gt=0)
    university: str = ""
    undergraduate_degree: str = ""
    undergraduate_degree_category: str = ""
    academic_discipline: str = ""
    preferred_technical_area: str = ""
    verified_context_path: str = ""
    verified_context_sha256: str = ""
    share_personal_projects: bool = False
    current_offers_summary: str = ""
    spoken_languages: tuple[str, ...] = ()
    internship_hours_per_week: int | None = Field(default=None, ge=1, le=168)
    internship_availability_text: str = ""

    @model_validator(mode="after")
    def grade_point_pair_is_bounded(self) -> Self:
        if (self.grade_point_average is None) != (self.grade_point_scale is None):
            raise ValueError("grade point average and scale must be configured together")
        if (
            self.grade_point_average is not None
            and self.grade_point_scale is not None
            and self.grade_point_average > self.grade_point_scale
        ):
            raise ValueError("grade point average cannot exceed its scale")
        return self


class AuthorizationSettings(SettingsModel):
    citizenships: tuple[str, ...] = ()
    current_work_authorization_by_country: dict[str, bool] = Field(default_factory=dict)
    requires_sponsorship_by_country: dict[str, bool] = Field(default_factory=dict)
    allow_apply_when_sponsorship_unknown: bool = False
    sponsorship_unknown_allowed_tiers: tuple[str, ...] = ()


class LocationSettings(SettingsModel):
    willing_to_relocate: bool = False
    allowed_countries: tuple[str, ...] = ()
    prohibited_countries: tuple[str, ...] = ()
    remote_from_india_allowed: bool = False
    on_site_allowed: bool = False
    hybrid_allowed: bool = False


class RoleSettings(SettingsModel):
    allowed_families: tuple[str, ...] = ()
    prohibited_families: tuple[str, ...] = ()
    maximum_requested_experience_years: int = Field(default=2, ge=0)
    tier_a_maximum_requested_experience_years: int = Field(default=3, ge=0)
    allow_stretch_roles: bool = True


class ApplicationSettings(SettingsModel):
    minimum_fit_score: float = Field(default=0.72, ge=0, le=1)
    maximum_applications_per_company: int = Field(default=5, gt=0)
    target_total_submissions: int | None = Field(default=None, gt=0)
    submit_optional_cover_letter: bool = False
    answer_optional_questions: bool = True
    skip_if_unknown_required_question: bool = True
    skip_if_captcha: bool = True
    skip_if_login_required: bool = True
    skip_if_salary_requires_number_and_policy_missing: bool = True
    skip_if_legal_attestation_unknown: bool = True
    skip_if_sensitive_policy_missing: bool = True
    generic_ats_submission_enabled: bool = False
    accept_recruiting_privacy_terms: bool = False

    @model_validator(mode="after")
    def generic_submission_stays_disabled(self) -> Self:
        if self.generic_ats_submission_enabled:
            raise ValueError("generic ATS submission is forbidden in V1")
        return self


class SalarySettings(SettingsModel):
    free_text_policy: str = "market_competitive"
    numeric_policy_by_country: dict[str, Decimal] = Field(default_factory=dict)
    internship_stipend_monthly_by_country: dict[str, Decimal] = Field(default_factory=dict)


class DemographicSettings(SettingsModel):
    default: str = "prefer_not_to_say"
    race_ethnicity: str | None = None
    gender_identity: str | None = None
    has_disability: bool | None = None
    is_veteran: bool | None = None
    answer_race_ethnicity_when_exact_option_available: bool = False
    answer_only_when_option_available: bool = True


class RateLimitSettings(SettingsModel):
    target_submissions_per_hour: int = Field(default=100, gt=0)
    max_submissions_per_hour: int = Field(default=120, gt=0)
    max_submissions_per_day: int = Field(default=1200, gt=0)
    min_seconds_between_submissions: Decimal = Field(default=Decimal("10"), ge=0)

    @model_validator(mode="after")
    def target_does_not_exceed_caps(self) -> Self:
        if self.target_submissions_per_hour > self.max_submissions_per_hour:
            raise ValueError("target hourly submissions cannot exceed the hard hourly cap")
        return self


class PaidAISettings(SettingsModel):
    total_budget_usd: Decimal = Field(default=Decimal("40"), gt=0)
    warning_usd: Decimal = Field(default=Decimal("28"), ge=0)
    disable_deep_research_usd: Decimal = Field(default=Decimal("34"), ge=0)
    hard_stop_usd: Decimal = Field(default=Decimal("40"), gt=0)
    stage_budgets_usd: dict[str, Decimal] = Field(default_factory=dict)

    @model_validator(mode="after")
    def thresholds_are_monotonic_and_bounded(self) -> Self:
        if not (
            self.warning_usd
            <= self.disable_deep_research_usd
            <= self.hard_stop_usd
            <= self.total_budget_usd
        ):
            raise ValueError("paid-AI thresholds must be monotonic and within total budget")
        if any(value < 0 for value in self.stage_budgets_usd.values()):
            raise ValueError("stage budgets cannot be negative")
        if sum(self.stage_budgets_usd.values(), Decimal(0)) > self.total_budget_usd:
            raise ValueError("stage budgets cannot exceed total paid-AI budget")
        return self


class CampaignSettings(SettingsModel):
    target_discovered_jobs: int = Field(default=7500, gt=0)
    target_prepared_applications: int = Field(default=1200, gt=0)
    target_submitted_applications: int = Field(default=1000, gt=0)


class RuntimeSettings(SettingsModel):
    discovery_workers: int = Field(default=16, gt=0)
    parsing_workers: int = Field(default=16, gt=0)
    research_workers: int = Field(default=4, gt=0)
    writing_workers: int = Field(default=6, gt=0)
    browser_workers: int = Field(default=4, gt=0, le=4)
    submission_workers: int = Field(default=4, gt=0, le=4)
    initial_active_browser_workers: int = Field(default=1, gt=0, le=4)
    initial_active_submission_workers: int = Field(default=1, gt=0, le=4)
    queue_prefetch: int = Field(default=20, gt=0)
    browser_context_isolation: bool = True
    one_active_application_per_context: bool = True

    @model_validator(mode="after")
    def active_workers_fit_configured_capacity(self) -> Self:
        if self.initial_active_browser_workers > self.browser_workers:
            raise ValueError("initial browser workers exceed configured browser capacity")
        if self.initial_active_submission_workers > self.submission_workers:
            raise ValueError("initial submission workers exceed configured submission capacity")
        if not self.browser_context_isolation or not self.one_active_application_per_context:
            raise ValueError("V1 requires isolated, single-application browser contexts")
        return self


class ReductionSettings(SettingsModel):
    browser_failure_rate_gte: float = Field(default=0.20, ge=0, le=1)
    changed_form_rate_gte: float = Field(default=0.10, ge=0, le=1)
    submission_uncertain_count_gte: int | None = Field(default=None, ge=1)


class StopSettings(SettingsModel):
    duplicate_risk_detected: bool = True
    submission_uncertain_count_gte: int = Field(default=1, ge=1)
    incorrect_sensitive_answer_detected: bool = True
    resume_hash_changed: bool = True
    autonomy_policy_hash_changed: bool = True
    paid_budget_hard_stop_reached: bool = True


class ThroughputSettings(SettingsModel):
    target_submissions_per_hour: int | None = Field(default=None, gt=0)
    hard_max_submissions_per_hour: int | None = Field(default=None, gt=0)
    hard_max_submissions_per_day: int | None = Field(default=None, gt=0)
    per_ats_max_concurrency: dict[str, int] = Field(
        default_factory=lambda: {"ashby": 2, "greenhouse": 2, "lever": 2, "generic": 0}
    )
    per_company_max_concurrency: int = Field(default=1, gt=0)
    evaluation_window: int = Field(default=25, gt=0)
    reduce_workers_when: ReductionSettings = Field(default_factory=ReductionSettings)
    stop_campaign_when: StopSettings = Field(default_factory=StopSettings)

    @model_validator(mode="after")
    def preserve_serialization_and_generic_ban(self) -> Self:
        if self.per_company_max_concurrency != 1:
            raise ValueError("V1 requires per-company submission serialization")
        if self.per_ats_max_concurrency.get("generic", 0) != 0:
            raise ValueError("generic ATS submission concurrency must be zero")
        return self


class ThroughputGuardSettings(SettingsModel):
    evaluation_window: int = Field(default=25, gt=0)
    reduce_workers_when: ReductionSettings = Field(default_factory=ReductionSettings)
    stop_campaign_when: StopSettings = Field(default_factory=StopSettings)


class TierBudget(SettingsModel):
    expected_volume: int = Field(gt=0)
    max_ai_cost_per_application_usd: Decimal = Field(ge=0)
    deep_company_research: bool
    max_answer_rewrites: int = Field(ge=0)


class NetworkSettings(SettingsModel):
    pretrusted_ats_domains: tuple[str, ...] = ()
    ats_domains: tuple[str, ...] = ()
    allow_provenance_admitted_public_https: bool = False
    deny_private_ip_ranges: bool = True
    deny_link_local_ranges: bool = True
    deny_reserved_ip_ranges: bool = True
    deny_file_scheme: bool = True
    deny_credential_bearing_urls: bool = True
    revalidate_redirects: bool = True
    deny_unapproved_redirects: bool = True


class EmailVerificationSettings(SettingsModel):
    enabled: bool = False
    provider: str = "disabled"
    oauth_scope: str = "https://www.googleapis.com/auth/gmail.readonly"
    poll_interval_seconds: int = Field(default=3, ge=2, le=30)
    timeout_seconds: int = Field(default=90, ge=10, le=300)
    allowed_senders: tuple[str, ...] = (
        "no-reply@greenhouse.io",
        "no-reply@us.greenhouse-mail.io",
        "no-reply@eu.greenhouse-mail.io",
        "no-reply@anz.greenhouse.io",
    )
    code_storage: str = "memory_only"
    redact_codes_in_logs: bool = True
    manual_fallback: bool = True

    @model_validator(mode="after")
    def enforce_narrow_readonly_policy(self) -> Self:
        if self.enabled and self.provider != "gmail":
            raise ValueError("email verification only supports the Gmail provider")
        if self.oauth_scope != "https://www.googleapis.com/auth/gmail.readonly":
            raise ValueError("email verification requires Gmail readonly scope")
        if self.code_storage != "memory_only" or not self.redact_codes_in_logs:
            raise ValueError("verification codes must remain memory-only and redacted")
        return self


class NoPeSettings(SettingsModel):
    """Validated configuration; omitted safety controls always remain fail-closed."""

    app_mode: str = DEFAULT_APP_MODE
    model_provider: str = DEFAULT_MODEL_PROVIDER
    web_provider: str = DEFAULT_WEB_PROVIDER
    submission_enabled: bool = DEFAULT_SUBMISSION_ENABLED
    external_network_enabled: bool = DEFAULT_EXTERNAL_NETWORK_ENABLED
    candidate: CandidateSettings = Field(default_factory=CandidateSettings)
    authorization: AuthorizationSettings = Field(default_factory=AuthorizationSettings)
    location: LocationSettings = Field(default_factory=LocationSettings)
    roles: RoleSettings = Field(default_factory=RoleSettings)
    application: ApplicationSettings = Field(default_factory=ApplicationSettings)
    salary: SalarySettings = Field(default_factory=SalarySettings)
    demographics: DemographicSettings = Field(default_factory=DemographicSettings)
    rate_limits: RateLimitSettings = Field(default_factory=RateLimitSettings)
    paid_ai: PaidAISettings = Field(default_factory=PaidAISettings)
    campaign: CampaignSettings = Field(default_factory=CampaignSettings)
    runtime: RuntimeSettings = Field(default_factory=RuntimeSettings)
    throughput: ThroughputSettings = Field(default_factory=ThroughputSettings)
    throughput_guard: ThroughputGuardSettings | None = None
    tier_budgets: dict[str, TierBudget] = Field(default_factory=dict)
    network: NetworkSettings = Field(default_factory=NetworkSettings)
    email_verification: EmailVerificationSettings = Field(default_factory=EmailVerificationSettings)

    def safety(self) -> ResolvedSafetySettings:
        return ResolvedSafetySettings(
            app_mode=self.app_mode,
            model_provider=self.model_provider,
            web_provider=self.web_provider,
            submission_enabled=self.submission_enabled,
            external_network_enabled=self.external_network_enabled,
        )

    def capabilities(
        self,
        *,
        run_id: str,
        release: RunRelease | None,
        attended: bool,
    ) -> RuntimeCapabilities:
        return resolve_runtime_capabilities(
            run_id=run_id,
            settings=self.safety(),
            release=release,
            attended=attended,
        )

    def sha256(self) -> str:
        payload = json.dumps(
            self.model_dump(mode="json"),
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode()).hexdigest()
